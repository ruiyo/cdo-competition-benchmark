#include "../Benchmarks/Benchmarks.h"
#include <cmath>
#include <iostream>
#include <iomanip>
#include <vector>
#include <stdexcept>
#include <algorithm>
#include <limits>
#include <cstdlib>
#include <fstream>
#include <string>

using namespace std;
void require(bool v,const char* msg){if(!v)throw runtime_error(msg);}
template<class F> void must_throw(F f){bool rejected=false;try{f();}catch(const exception&){rejected=true;}require(rejected,"Expected rejection");}
int main(int argc,char** argv){
    try{
        const bool fixture=argc>1&&string(argv[1])=="--fixture";
        const int count=fixture?4:28;
        double max_rel=0;int checked=0;
        for(int k=1;k<=count;++k){
            Benchmarks p("F"+to_string(k),2);
            int d=p.getDimension();vector<vector<double>> xs(5,vector<double>(d,0.0));
            const char* env=getenv("CDO_BENCHMARK_DIR");string dir=env?env:"../Benchmarks";
            ifstream f(dir+"/data/xopt_"+to_string(d)+"D");
            for(double& x:xs[0])require(bool(f>>x),"Missing xopt fixture");
            for(int j=0;j<d;++j){xs[2][j]=80*sin(j*1.23+.3);xs[3][j]=p.getMaxX();xs[4][j]=p.getMinX();}
            for(auto& x:xs){
                double a=p.global_eva(x.data()), b=p.global_mean_of_locals(x.data());
                require(isfinite(a)&&isfinite(b),"Non-finite evaluation");
                double e=abs(a-b)/max(1.0,abs(a));max_rel=max(max_rel,e);require(e<1e-8,"Global/mean-local mismatch");++checked;
            }
            require(p.eva_count==0,"Trusted evaluation consumed algorithm budget");
            must_throw([&]{p.local_eva(xs[1].data(),-1);});
            auto bad=xs[1];bad[0]=numeric_limits<double>::quiet_NaN();must_throw([&]{p.local_eva(bad.data(),0);});
            bad=xs[1];bad[0]=p.getMaxX()+1;must_throw([&]{p.local_eva(bad.data(),0);});
            require(p.eva_count==0,"Invalid evaluations counted");
            p.local_eva(xs[1].data(),0);p.local_eva(xs[1].data(),0);require(p.reachMaxEva()&&p.remaining()==0,"Budget threshold not detected");
            require(isfinite(p.local_eva(xs[1].data(),0)),"Over-threshold evaluation must remain valid");
            require(p.eva_count==3&&p.remaining()==-1&&p.reachMaxEva(),"Soft budget counter mismatch");
            if(!fixture&&k==11){double a=p.global_eva(xs[1].data());require(abs(a-13685.294653977413)/13685.294653977413<1e-8,"F11 correction does not match original-data oracle");}
        }
        if(!fixture){Benchmarks p("F1");vector<double> zero(p.getDimension(),0.0);require(abs(p.global_eva(zero.data())-45424358.467089705)/45424358.467089705<1e-8,"F1 original-data oracle mismatch");}
        must_throw([]{Benchmarks missing("F999");});
        cout<<setprecision(17)<<"ORACLE_PASS cases="<<count<<" points="<<checked<<" max_relative_error="<<max_rel<<endl;return 0;
    }catch(const exception& e){cerr<<"ORACLE_FAIL "<<e.what()<<endl;return 1;}
}
