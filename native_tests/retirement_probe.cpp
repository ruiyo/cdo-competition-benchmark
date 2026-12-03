#include "../framework/framework.h"
#include "../framework/neighbor_protocol.h"
#include <numeric>
#include <stdexcept>
#include <vector>

// Uses the exact same stop-handshake implementation as MASOIE. Ranks retire
// at deliberately different local rounds; remaining neighbors continue.
void agent_function(Framework* h){
    int rank=h->get_self_id();auto neighbors=h->get_neighbor_id();
    std::vector<int> active(neighbors.size());std::iota(active.begin(),active.end(),0);
    std::vector<double> x(h->get_problem_dim(),0.0);
    h->local_evaluation(x.data());
    int stop_round=1+rank%4;
    for(int r=0;;++r){
        bool stop=r>=stop_round;
        active=cdo::exchange_control(h,neighbors,active,stop);
        if(stop)break;
        std::vector<double> tx(active.size(),rank+1000.0*r),rx(active.size(),-1);
        std::vector<MPI_Request> req(2*active.size(),MPI_REQUEST_NULL);
        for(size_t k=0;k<active.size();++k)h->Message_Irecv(&rx[k],1,MPI_DOUBLE,neighbors[active[k]],cdo::TAG_SWARM,&req[k]);
        for(size_t k=0;k<active.size();++k)h->Message_Isend(&tx[k],1,MPI_DOUBLE,neighbors[active[k]],cdo::TAG_SWARM,&req[active.size()+k]);
        cdo::wait_all(req);
        for(size_t k=0;k<active.size();++k)if(rx[k]!=neighbors[active[k]]+1000.0*r)throw std::runtime_error("Retirement probe round/payload mismatch");
    }
    h->submit_final_solution(x.data());
}
