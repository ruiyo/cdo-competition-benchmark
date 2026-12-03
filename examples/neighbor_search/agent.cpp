// Interface example, not a competitive baseline. One individual per neighbor.
#include "framework.h"
#include <cstdlib>
#include <limits>
#include <vector>

void agent_function(Framework* h){
    const int d=h->get_problem_dim();
    const auto neighbors=h->get_neighbor_id();
    const size_t k=neighbors.size();
    std::vector<double> best(d),candidate(d),received(k*d);
    double best_value=std::numeric_limits<double>::infinity();
    auto evaluate=[&](const std::vector<double>& x){
        const double f=h->local_evaluation(x.data());
        if(f<best_value){best_value=f;best=x;}
    };
    auto randomize=[&](){
        for(double& v:candidate)v=h->get_lower_bound()+(h->get_upper_bound()-h->get_lower_bound())*(double(std::rand())/RAND_MAX);
    };
    randomize();evaluate(candidate);
    do {
        for(int i=0;i<2;++i){randomize();evaluate(candidate);}
        std::vector<MPI_Request> req(2*k,MPI_REQUEST_NULL);
        for(size_t j=0;j<k;++j)h->Message_Irecv(received.data()+j*d,d,MPI_DOUBLE,neighbors[j],42,&req[j]);
        for(size_t j=0;j<k;++j)h->Message_Isend(best.data(),d,MPI_DOUBLE,neighbors[j],42,&req[k+j],1);
        if(k)cdo_mpi_check(MPI_Waitall(static_cast<int>(req.size()),req.data(),MPI_STATUSES_IGNORE),"example wait");
        candidate=best;
        for(int i=0;i<d;++i){
            for(size_t j=0;j<k;++j)candidate[i]+=received[j*d+i];
            candidate[i]/=double(k+1);
            if(candidate[i]<h->get_lower_bound())candidate[i]=h->get_lower_bound();
            if(candidate[i]>h->get_upper_bound())candidate[i]=h->get_upper_bound();
        }
        evaluate(candidate);
    }while(!h->reachMaxEva());
    h->submit_final_solution(best.data());
}
