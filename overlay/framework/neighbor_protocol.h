#ifndef CDO_NEIGHBOR_PROTOCOL_H
#define CDO_NEIGHBOR_PROTOCOL_H
#include "framework.h"
#include <stdexcept>

// The original optimizer may retire at different local iterations. An edge is
// removed only after BOTH ends have completed its control exchange. No global
// collective or hidden global decision is used by the optimization algorithm.
namespace cdo {
constexpr int TAG_CONTROL=5;
constexpr int TAG_SWARM=1;
inline void wait_all(std::vector<MPI_Request>& req){
    if(!req.empty())cdo_mpi_check(MPI_Waitall(static_cast<int>(req.size()),req.data(),MPI_STATUSES_IGNORE),"MPI_Waitall");
}
inline std::vector<int> exchange_control(Framework* h,const std::vector<int>& neighbors,const std::vector<int>& active,bool stopping){
    std::vector<int> tx(active.size(),stopping?1:0),rx(active.size(),-1);
    std::vector<MPI_Request> req(2*active.size(),MPI_REQUEST_NULL);
    for(size_t k=0;k<active.size();++k)h->Message_Irecv(&rx[k],1,MPI_INT,neighbors[active[k]],TAG_CONTROL,&req[k]);
    for(size_t k=0;k<active.size();++k)h->Control_Isend(&tx[k],1,MPI_INT,neighbors[active[k]],TAG_CONTROL,&req[active.size()+k]);
    wait_all(req);
    std::vector<int> next;
    for(size_t k=0;k<active.size();++k){
        if(rx[k]!=0&&rx[k]!=1)throw std::runtime_error("Invalid neighbor control flag");
        if(!stopping&&rx[k]==0)next.push_back(active[k]);
    }
    return next;
}
}
#endif
