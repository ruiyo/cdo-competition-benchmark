#include "../framework/framework.h"
#include <stdexcept>
#include <algorithm>
#include <vector>
#include <cmath>

// Engineering check, NOT an optimization algorithm or leaderboard submission.
void agent_function(Framework* h){
    const int id=h->get_self_id(), n=h->get_agent_num();
    auto nei=h->get_neighbor_id();const size_t k=nei.size();
    std::vector<double> x(h->get_problem_dim(),0.0);
    if(!std::isfinite(h->local_evaluation(x.data()))||h->get_fes()!=1||h->get_remaining_fes()!=0)throw std::runtime_error("Probe FE failure");
    if(!h->reachMaxEva())throw std::runtime_error("Probe budget threshold not reached");
    if(!std::isfinite(h->local_evaluation(x.data()))||h->get_fes()!=2||h->get_remaining_fes()!=-1||!h->reachMaxEva())throw std::runtime_error("Probe soft FE budget failure");
    for(int peer=0;peer<n;++peer)if(peer!=id&&std::find(nei.begin(),nei.end(),peer)==nei.end()){
        bool rejected=false;MPI_Request req=MPI_REQUEST_NULL;double value=id;
        try{h->Message_Isend(&value,1,MPI_DOUBLE,peer,77,&req);}catch(const std::exception&){rejected=true;}
        if(!rejected)throw std::runtime_error("Probe non-neighbor request accepted");break;
    }
    // Send two complete individuals per neighbor; coordinates and datatype are
    // not the score. Also send one scalar-only algorithm message per neighbor.
    const int count=2*h->get_problem_dim();
    std::vector<double> rx(k*count),tx(k*count,static_cast<double>(id));std::vector<MPI_Request> req(2*k,MPI_REQUEST_NULL);
    if(k){
        bool rejected=false;MPI_Request invalid=MPI_REQUEST_NULL;
        try{h->Message_Isend(tx.data(),count,MPI_DOUBLE,nei[0],89,&invalid,count+1);}catch(const std::exception&){rejected=true;}
        if(!rejected)throw std::runtime_error("Invalid population count accepted");
    }
    for(size_t j=0;j<k;++j)h->Message_Irecv(rx.data()+j*count,count,MPI_DOUBLE,nei[j],88,&req[j]);
    for(size_t j=0;j<k;++j)h->Message_Isend(tx.data()+j*count,count,MPI_DOUBLE,nei[j],88,&req[k+j],2);
    if(!req.empty())cdo_mpi_check(MPI_Waitall(static_cast<int>(req.size()),req.data(),MPI_STATUSES_IGNORE),"probe Waitall");
    for(size_t j=0;j<k;++j)for(int t=0;t<count;++t)if(rx[j*count+t]!=nei[j])throw std::runtime_error("Probe invalid payload");
    std::vector<int> scalar_rx(k,-1);std::vector<MPI_Request> scalar_req(k,MPI_REQUEST_NULL);
    for(size_t j=0;j<k;++j)h->Message_Irecv(&scalar_rx[j],1,MPI_INT,nei[j],90,&scalar_req[j]);
    for(size_t j=0;j<k;++j) {int value=id;h->Message_Send(&value,1,MPI_INT,nei[j],90);}
    if(!scalar_req.empty())cdo_mpi_check(MPI_Waitall(static_cast<int>(scalar_req.size()),scalar_req.data(),MPI_STATUSES_IGNORE),"scalar probe Waitall");
    for(size_t j=0;j<k;++j)if(scalar_rx[j]!=nei[j])throw std::runtime_error("Probe invalid scalar payload");
    if(h->get_commu_cost()!=4*k||h->get_commu_messages()!=2*k||h->get_commu_population()!=2*k||h->get_control_messages()!=0)throw std::runtime_error("Probe logical communication accounting failure");
    h->submit_final_solution(x.data());
}
