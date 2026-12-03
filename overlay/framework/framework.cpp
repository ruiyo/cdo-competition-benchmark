#include "framework.h"
#include "../Benchmarks/Benchmarks.h"
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <utility>

void cdo_mpi_check(int rc,const char* call){
    if(rc!=MPI_SUCCESS) {
        char error[MPI_MAX_ERROR_STRING];int len=0;
        MPI_Error_string(rc,error,&len);
        throw std::runtime_error(std::string(call)+": "+std::string(error,len));
    }
}
Framework::Framework(int id,string f,int budget,bool only):agent_id(id),pFunc(new Benchmarks(std::move(f),budget)),budget_only_(only){
    if(id<0||id>=get_agent_num())throw std::runtime_error("Rank is outside benchmark node range");
    neighbor_id=pFunc->getNeighbors(id);
    final_solution.resize(get_problem_dim());
}
Framework::~Framework()=default;
void Framework::check_neighbor(int peer)const{
    if(std::find(neighbor_id.begin(),neighbor_id.end(),peer)==neighbor_id.end())
        throw std::runtime_error("Non-neighbor communication rejected");
}
void Framework::check_message(int count,MPI_Datatype datatype)const{
    if(count<0||datatype==MPI_DATATYPE_NULL)throw std::runtime_error("Invalid message count/datatype");
}
void Framework::check_population_count(int count,int population_count)const{
    if(population_count<0||population_count>count)
        throw std::runtime_error("Invalid logical population count");
}
void Framework::account(int population_count){
    const std::uint64_t delta=1+static_cast<std::uint64_t>(population_count);
    if(delta>std::numeric_limits<std::uint64_t>::max()-get_commu_cost())
        throw std::runtime_error("Communication counter overflow");
    ++commu_messages;commu_population+=static_cast<std::uint64_t>(population_count);
}
void Framework::account_control(){
    if(control_messages==std::numeric_limits<std::uint64_t>::max())throw std::runtime_error("Control counter overflow");
    ++control_messages;
}
int Framework::Message_Send(void* buf,int count,MPI_Datatype dt,int dest,int tag,int population_count){
    check_neighbor(dest);check_message(count,dt);check_population_count(count,population_count);
    int rc=MPI_Send(buf,count,dt,dest,tag,MPI_COMM_WORLD);cdo_mpi_check(rc,"MPI_Send");account(population_count);return rc;
}
int Framework::Message_Recv(void* buf,int count,MPI_Datatype dt,int src,int tag,MPI_Status* st){
    check_neighbor(src);check_message(count,dt);
    int rc=MPI_Recv(buf,count,dt,src,tag,MPI_COMM_WORLD,st);cdo_mpi_check(rc,"MPI_Recv");return rc;
}
int Framework::Message_Isend(void* buf,int count,MPI_Datatype dt,int dest,int tag,MPI_Request* req,int population_count){
    check_neighbor(dest);check_message(count,dt);check_population_count(count,population_count);if(!req)throw std::runtime_error("Null send request");
    int rc=MPI_Isend(buf,count,dt,dest,tag,MPI_COMM_WORLD,req);cdo_mpi_check(rc,"MPI_Isend");account(population_count);return rc;
}
int Framework::Control_Isend(void* buf,int count,MPI_Datatype dt,int dest,int tag,MPI_Request* req){
    check_neighbor(dest);check_message(count,dt);if(!req)throw std::runtime_error("Null control request");
    int rc=MPI_Isend(buf,count,dt,dest,tag,MPI_COMM_WORLD,req);cdo_mpi_check(rc,"MPI_Isend control");account_control();return rc;
}
int Framework::Message_Irecv(void* buf,int count,MPI_Datatype dt,int src,int tag,MPI_Request* req){
    check_neighbor(src);check_message(count,dt);if(!req)throw std::runtime_error("Null recv request");
    int rc=MPI_Irecv(buf,count,dt,src,tag,MPI_COMM_WORLD,req);cdo_mpi_check(rc,"MPI_Irecv");return rc;
}
int Framework::get_agent_num()const{return pFunc->getNodeNum();}
int Framework::get_problem_dim()const{return pFunc->getDimension();}
double Framework::get_lower_bound()const{return pFunc->getMinX();}
double Framework::get_upper_bound()const{return pFunc->getMaxX();}
double Framework::local_evaluation(const double* x){return pFunc->local_eva(x,agent_id);}
int Framework::get_fes()const{return pFunc->eva_count;}
int Framework::get_remaining_fes()const{return pFunc->remaining();}
bool Framework::reachMaxEva(){return pFunc->reachMaxEva();}
vector<double> Framework::get_adjacent_weights()const{
    double** W=pFunc->getNetworkGraph();vector<double> weights;for(int j:neighbor_id)weights.push_back(W[agent_id][j]);return weights;
}
void Framework::submit_final_solution(const double* x){
    if(!x)throw std::runtime_error("Null final solution");
    for(int j=0;j<get_problem_dim();++j)if(!std::isfinite(x[j])||x[j]<get_lower_bound()||x[j]>get_upper_bound())throw std::runtime_error("Invalid final solution");
    std::copy(x,x+get_problem_dim(),final_solution.begin());submitted=true;
}
