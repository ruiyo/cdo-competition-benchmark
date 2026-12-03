#include "framework.h"
#include "../Benchmarks/Benchmarks.h"
#include <iostream>
#include <iomanip>
#include <fstream>
#include <stdexcept>
#include <cmath>
#include <limits>
#include <numeric>
#include <cstdlib>
#include <cstdint>
#include <algorithm>

void agent_function(Framework*);
namespace {
struct Options {std::string id,termination="natural",solutions;unsigned long long seed=2026;int budget=3000000;};
unsigned long long parse_uint(const std::string& s){
    if(s.empty()||s.find_first_not_of("0123456789")!=std::string::npos)throw std::runtime_error("Invalid unsigned integer: "+s);
    size_t used=0;auto n=std::stoull(s,&used);if(used!=s.size())throw std::runtime_error("Invalid integer");return n;
}
Options parse(int argc,char** argv){
    if(argc<2)throw std::runtime_error("Usage: program F1 [--seed N] [--max-fes N] [--termination natural|budget] [--solutions PATH]");
    Options o;o.id=argv[1];
    for(int i=2;i<argc;++i){std::string key=argv[i];if(i+1>=argc)throw std::runtime_error("Missing option value: "+key);std::string v=argv[++i];
        if(key=="--seed")o.seed=parse_uint(v);
        else if(key=="--max-fes"){auto n=parse_uint(v);if(n==0||n>std::numeric_limits<int>::max())throw std::runtime_error("Invalid FE budget");o.budget=static_cast<int>(n);}
        else if(key=="--termination"){if(v!="budget"&&v!="natural")throw std::runtime_error("Invalid termination mode");o.termination=v;}
        else if(key=="--solutions")o.solutions=v;
        else throw std::runtime_error("Unknown option: "+key);
    }
    return o;
}
unsigned int rank_seed(unsigned long long seed,int rank){
    // Stable SplitMix64 derivation; C RNG is isolated in each MPI rank.
    std::uint64_t x=static_cast<std::uint64_t>(seed)+0x9e3779b97f4a7c15ULL*(static_cast<std::uint64_t>(rank)+1);
    x=(x^(x>>30))*0xbf58476d1ce4e5b9ULL;x=(x^(x>>27))*0x94d049bb133111ebULL;x^=x>>31;
    return static_cast<unsigned int>(x);
}
template<class T> void json_array(std::ostream& s,const std::vector<T>& a){s<<'[';for(size_t i=0;i<a.size();++i){if(i)s<<',';s<<a[i];}s<<']';}
}
int main(int argc,char** argv){
    if(MPI_Init(&argc,&argv)!=MPI_SUCCESS)return 2;
    int rank=-1,size=0;
    try{
        cdo_mpi_check(MPI_Comm_set_errhandler(MPI_COMM_WORLD,MPI_ERRORS_RETURN),"MPI_Comm_set_errhandler");
        cdo_mpi_check(MPI_Comm_rank(MPI_COMM_WORLD,&rank),"MPI_Comm_rank");
        cdo_mpi_check(MPI_Comm_size(MPI_COMM_WORLD,&size),"MPI_Comm_size");
        Options o=parse(argc,argv);
        // Validate rank count before constructing the optimizer.
        Benchmarks spec(o.id,o.budget);
        if(size!=spec.getNodeNum())throw std::runtime_error("MPI rank count does not match benchmark node count");
        Framework handler(rank,o.id,o.budget,o.termination=="budget");
        std::srand(rank_seed(o.seed,rank));
        int d=handler.get_problem_dim();
        cdo_mpi_check(MPI_Barrier(MPI_COMM_WORLD),"start barrier");
        const double begin=MPI_Wtime();
        agent_function(&handler);
        if(!handler.has_final_solution())throw std::runtime_error("Agent did not submit a solution");
        const int fes=handler.get_fes();
        if(fes<0)throw std::runtime_error("Invalid final FE counter");
        unsigned long long cost=handler.get_commu_cost(),events=handler.get_commu_messages(),population=handler.get_commu_population(),control=handler.get_control_messages();
        const double elapsed=MPI_Wtime()-begin;
        std::vector<double> all(rank==0?static_cast<size_t>(size)*d:0);
        std::vector<int> all_fes(rank==0?size:0);
        std::vector<unsigned long long> all_cost(rank==0?size:0),all_events(rank==0?size:0),all_population(rank==0?size:0),all_control(rank==0?size:0);
        std::vector<double> all_elapsed(rank==0?size:0);
        cdo_mpi_check(MPI_Gather(handler.get_final_solution().data(),d,MPI_DOUBLE,all.data(),d,MPI_DOUBLE,0,MPI_COMM_WORLD),"solution gather");
        cdo_mpi_check(MPI_Gather(&fes,1,MPI_INT,all_fes.data(),1,MPI_INT,0,MPI_COMM_WORLD),"FE gather");
        cdo_mpi_check(MPI_Gather(&cost,1,MPI_UNSIGNED_LONG_LONG,all_cost.data(),1,MPI_UNSIGNED_LONG_LONG,0,MPI_COMM_WORLD),"cost gather");
        cdo_mpi_check(MPI_Gather(&events,1,MPI_UNSIGNED_LONG_LONG,all_events.data(),1,MPI_UNSIGNED_LONG_LONG,0,MPI_COMM_WORLD),"event gather");
        cdo_mpi_check(MPI_Gather(&population,1,MPI_UNSIGNED_LONG_LONG,all_population.data(),1,MPI_UNSIGNED_LONG_LONG,0,MPI_COMM_WORLD),"population gather");
        cdo_mpi_check(MPI_Gather(&control,1,MPI_UNSIGNED_LONG_LONG,all_control.data(),1,MPI_UNSIGNED_LONG_LONG,0,MPI_COMM_WORLD),"control gather");
        cdo_mpi_check(MPI_Gather(&elapsed,1,MPI_DOUBLE,all_elapsed.data(),1,MPI_DOUBLE,0,MPI_COMM_WORLD),"time gather");
        if(rank==0){
            std::vector<double> mean(d,0.0);
            for(int i=0;i<size;++i)for(int j=0;j<d;++j)mean[j]+=all[static_cast<size_t>(i)*d+j];
            for(double& v:mean)v/=size;
            // Keep the original metric: mean Euclidean distance to the mean, not MSE.
            double disagreement=0;
            for(int i=0;i<size;++i){double dist=0;for(int j=0;j<d;++j){double delta=all[static_cast<size_t>(i)*d+j]-mean[j];dist+=delta*delta;}disagreement+=std::sqrt(dist);}
            disagreement/=size;
            const double fitness=spec.global_eva(mean.data());
            const double mean_local=spec.global_mean_of_locals(mean.data());
            if(!std::isfinite(fitness)||!std::isfinite(disagreement)||!std::isfinite(mean_local))throw std::runtime_error("Non-finite final metric");
            if(std::abs(fitness-mean_local)>1e-8*std::max(1.0,std::abs(fitness)))throw std::runtime_error("Global evaluator differs from mean of locals");
            auto total_cost=std::accumulate(all_cost.begin(),all_cost.end(),0ULL);
            auto total_events=std::accumulate(all_events.begin(),all_events.end(),0ULL);
            auto total_population=std::accumulate(all_population.begin(),all_population.end(),0ULL);
            auto total_control=std::accumulate(all_control.begin(),all_control.end(),0ULL);
            std::vector<int> overrun(size);
            for(int i=0;i<size;++i)overrun[i]=std::max(0,all_fes[i]-o.budget);
            auto total_overrun=std::accumulate(overrun.begin(),overrun.end(),0ULL);
            auto total_fes=std::accumulate(all_fes.begin(),all_fes.end(),0ULL);
            if(!o.solutions.empty()){
                std::ofstream f(o.solutions);if(!f)throw std::runtime_error("Cannot write final solution file");
                f<<std::setprecision(17);for(int i=0;i<size;++i){for(int j=0;j<d;++j){if(j)f<<',';f<<all[static_cast<size_t>(i)*d+j];}f<<'\n';}if(!f)throw std::runtime_error("Error writing final solution file");
            }
            std::cout<<std::setprecision(17)<<"CDO_RESULT_JSON {\"schema\":2,\"status\":\"ok\",\"problem\":\""<<o.id<<"\",\"seed\":"<<o.seed<<",\"max_fes\":"<<o.budget<<",\"termination\":\""<<o.termination<<"\",\"nodes\":"<<size<<",\"dimension\":"<<d
                <<",\"fitness\":"<<fitness<<",\"global_mean_local\":"<<mean_local<<",\"disagreement\":"<<disagreement
                <<",\"communication_cost_total\":"<<total_cost<<",\"communication_cost_mean\":"<<static_cast<double>(total_cost)/size
                <<",\"communication_events_total\":"<<total_events<<",\"communicated_population_total\":"<<total_population<<",\"control_messages_total\":"<<total_control
                <<",\"fes_total\":"<<total_fes<<",\"fes_min\":"<<*std::min_element(all_fes.begin(),all_fes.end())<<",\"fes_max\":"<<*std::max_element(all_fes.begin(),all_fes.end())
                <<",\"fes_overrun_max\":"<<*std::max_element(overrun.begin(),overrun.end())<<",\"fes_overrun_total\":"<<total_overrun
                <<",\"elapsed_seconds\":"<<*std::max_element(all_elapsed.begin(),all_elapsed.end())<<",\"fes_per_node\":";
            json_array(std::cout,all_fes);std::cout<<",\"fes_overrun_per_node\":";json_array(std::cout,overrun);
            std::cout<<",\"cost_per_node\":";json_array(std::cout,all_cost);
            std::cout<<",\"events_per_node\":";json_array(std::cout,all_events);
            std::cout<<",\"population_per_node\":";json_array(std::cout,all_population);
            std::cout<<",\"control_messages_per_node\":";json_array(std::cout,all_control);std::cout<<"}"<<std::endl;
        }
        cdo_mpi_check(MPI_Barrier(MPI_COMM_WORLD),"end barrier");
        return MPI_Finalize()==MPI_SUCCESS?0:2;
    }catch(const std::exception& e){std::cerr<<"CDO_ERROR rank="<<rank<<" "<<e.what()<<std::endl;MPI_Abort(MPI_COMM_WORLD,2);return 2;}
}
