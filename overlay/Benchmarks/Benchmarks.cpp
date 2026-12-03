#include "Benchmarks.h"
#include "BaseFunction.h" // original upstream file; intentionally not modified
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <cmath>
#include <cstdlib>
#include <algorithm>
#include <limits>

using std::string;
using std::vector;
using std::runtime_error;

vector<vector<double>> Benchmarks::load_matrix(const string& filename,int rows,int cols) {
    std::ifstream in(filename);
    if(!in) throw runtime_error("Cannot open benchmark data: "+filename);
    vector<vector<double>> result;
    string line;
    while(std::getline(in,line)) {
        std::istringstream ss(line); vector<double> row; double v;
        while(ss>>v) {if(!std::isfinite(v)) throw runtime_error("Non-finite matrix value: "+filename); row.push_back(v);}
        if(!ss.eof()) throw runtime_error("Malformed matrix: "+filename);
        if(row.empty()) continue;
        if(static_cast<int>(row.size())!=cols) throw runtime_error("Wrong matrix columns: "+filename);
        result.push_back(std::move(row));
    }
    if(static_cast<int>(result.size())!=rows) throw runtime_error("Wrong matrix rows: "+filename);
    return result;
}

Benchmarks::Benchmarks(string ID,int budget): id_(std::move(ID)),max_eva_times(budget) {
    if(budget<=0) throw runtime_error("FE budget must be positive");
    const char* env=std::getenv("CDO_BENCHMARK_DIR");
    string dir=env?env:"../Benchmarks";
    std::ifstream cfg(dir+"/manifest.tsv");
    if(!cfg) throw runtime_error("Missing manifest.tsv; run tools/prepare.py first");
    string line; bool found=false;
    while(std::getline(cfg,line)) {
        if(line.empty() || line[0]=='#') continue;
        std::istringstream ss(line); string fid,b0,b1,extra; int n,d,r,s,h; double lo,hi,w;
        if(!(ss>>fid>>n>>d>>lo>>hi>>r>>s>>h>>w>>b0>>b1) || (ss>>extra)) throw runtime_error("Malformed benchmark manifest");
        if(fid!=id_) continue;
        if(found) throw runtime_error("Duplicate benchmark: "+id_);
        n_=n;d_=d;lo_=lo;hi_=hi;rotate_=r!=0;shift_=s!=0;hetero_=h!=0;weight_=w;base0_=b0;base1_=b1;found=true;
        if((r!=0&&r!=1)||(s!=0&&s!=1)||(h!=0&&h!=1)) throw runtime_error("Invalid manifest flags");
    }
    if(!found) throw runtime_error("Unknown benchmark ID: "+id_);
    if(n_<2||d_<2||!std::isfinite(lo_)||!std::isfinite(hi_)||!(lo_<hi_)||!std::isfinite(weight_)) throw runtime_error("Invalid benchmark configuration");
    const vector<string> types={"elliptic","rosenbrock","schwefel","griewank","rastrigin","ackley","ellipsoid"};
    if(std::find(types.begin(),types.end(),base0_)==types.end()||std::find(types.begin(),types.end(),base1_)==types.end()) throw runtime_error("Unknown local function");
    string data=dir+"/data/", n=std::to_string(n_), d=std::to_string(d_);
    A_=load_matrix(data+"A_"+n+"n"+d+"D",n_,d_);
    W_=load_matrix(data+"W_"+n+"n",n_,n_);
    if(rotate_) R_=load_matrix(data+"R_"+d+"D",d_,d_);
    shift_vector_=shift_?load_matrix(data+"xopt_"+d+"D",1,d_)[0]:vector<double>(d_,0.0);
    for(int i=0;i<n_;++i) {
        double sum=0;
        for(int j=0;j<n_;++j) {
            if(W_[i][j]<0) throw runtime_error("Negative mixing weight");
            sum+=W_[i][j];
            if((W_[i][j]>0)!=(W_[j][i]>0)) throw runtime_error("This baseline requires reciprocal adjacency");
        }
        if(std::abs(sum-1.0)>1e-8) throw runtime_error("W row is not stochastic");
        W_ptr_.push_back(W_[i].data());
    }
}

void Benchmarks::validate_x(const double* x) const {
    if(!x) throw runtime_error("Null solution");
    for(int j=0;j<d_;++j) if(!std::isfinite(x[j])||x[j]<lo_||x[j]>hi_) throw runtime_error("Non-finite or out-of-bounds solution");
}

vector<double> Benchmarks::transformed(const double* x) const {
    vector<double> z(d_),out(d_,0.0);
    for(int j=0;j<d_;++j) z[j]=x[j]-shift_vector_[j];
    if(!rotate_) return z;
    // Keep the original multiply order and rotation convention.
    for(int i=d_-1;i>=0;--i) for(int j=d_-1;j>=0;--j) out[i]+=z[j]*R_[i][j];
    return out;
}

// The original BaseFunction methods mutate z for some function types.
// Preserve that behavior before the original A_i * z linear term.
static double base_value(const string& type,vector<double>& z) {
    int d=static_cast<int>(z.size());
    if(type=="elliptic") return elliptic(z.data(),d);
    if(type=="rosenbrock") return rosenbrock(z.data(),d);
    if(type=="schwefel") return schwefel(z.data(),d);
    if(type=="griewank") return griewank(z.data(),d);
    if(type=="rastrigin") return rastrigin(z.data(),d);
    if(type=="ackley") return ackley(z.data(),d);
    if(type=="ellipsoid") return ellipsoid(z.data(),d);
    throw runtime_error("Unknown base function: "+type);
}

double Benchmarks::raw_base(const double* x,const string& type,int group) const {
    vector<double> z=transformed(x);
    double result=base_value(type,z);
    if(group>=0) for(int j=0;j<d_;++j) result+=A_[group][j]*z[j]*weight_;
    if(!std::isfinite(result)) throw runtime_error("Non-finite objective value");
    return result;
}

double Benchmarks::raw_local(const double* x,int i) const {
    if(i<0||i>=n_) throw runtime_error("Invalid local node index");
    return raw_base(x,hetero_&&i%2?base1_:base0_,i);
}

double Benchmarks::local_eva(const double* x,int i) {
    if(i<0||i>=n_) throw runtime_error("Invalid local node index");
    validate_x(x);
    // Original soft budget: complete all evaluations in the current iteration.
    // The optimizer calls reachMaxEva() at its normal stopping boundary.
    if(eva_count==std::numeric_limits<int>::max()) throw runtime_error("FE counter overflow");
    const double value=raw_local(x,i);
    ++eva_count;
    return value;
}
bool Benchmarks::reachMaxEva(){
    if(eva_count>=max_eva_times)reach_max_eva_times=true;
    return reach_max_eva_times;
}

double Benchmarks::global_mean_of_locals(const double* x) const {
    validate_x(x);double s=0;
    for(int i=0;i<n_;++i) s+=raw_local(x,i);
    double r=s/n_;if(!std::isfinite(r))throw runtime_error("Non-finite global mean");return r;
}

double Benchmarks::global_eva(const double* x) const {
    validate_x(x);
    // Original 2025 scoring uses the mean, not the sum; homogeneous A columns sum to 0.
    if(hetero_) return global_mean_of_locals(x);
    return raw_base(x,base0_,-1);
}
std::vector<int> Benchmarks::getNeighbors(int i) const {
    if(i<0||i>=n_)throw runtime_error("Invalid agent index");
    vector<int> neighbors;
    for(int j=0;j<n_;++j)if(i!=j&&W_[i][j]>0)neighbors.push_back(j);
    return neighbors;
}
