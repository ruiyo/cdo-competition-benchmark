/* Derived from the upstream TEVC2024-MASOIE example.
 T.-Y. Chen, W.-N. Chen, F.-F. Wei, X.-M. Hu and J. Zhang,
 Multi-Agent Swarm Optimization With Adaptive Internal and External Learning
 for Complex Consensus-Based Distributed Optimization, IEEE TEVC,
 DOI: 10.1109/TEVC.2024.3380436.
 Phase 1: retain the LLSO, external learning, parameters and representative;
 repair MPI request lifetimes and neighbor retirement; preserve soft FE budget.
*/
#include "../framework/framework.h"
#include "../framework/neighbor_protocol.h"
#include "internal_optimizer.h" // original upstream LLSO implementation, unchanged
#include <Eigen/Dense>
#include <algorithm>
#include <numeric>
#include <cfloat>
#include <stdexcept>
using namespace std;
using namespace Eigen;

namespace {
constexpr int swarmSize=300;
constexpr int initial_interval=4;
constexpr int no_improve_tolerant=10;
constexpr double termination_threshold=1E-5;

}

void agent_function(Framework* handler){
    const int dim=handler->get_problem_dim();
    const double lb=handler->get_lower_bound(),ub=handler->get_upper_bound();
    const vector<int> nei_list=handler->get_neighbor_id();
    const vector<double> nei_weight=handler->get_adjacent_weights();
    const int nei_num=static_cast<int>(nei_list.size());
    vector<int> active(nei_num);iota(active.begin(),active.end(),0);
    int interval=initial_interval;
    MatrixXd swarm_x=(MatrixXd::Random(swarmSize,dim).array()/2+0.5).array()*(ub-lb)+lb;
    MatrixXd external_swarm_v=MatrixXd::Zero(swarmSize,dim);
    VectorXd swarm_fit=VectorXd::Zero(swarmSize);
    auto evaluate_population=[&](){
        for(int j=0;j<swarmSize;++j){VectorXd inv=swarm_x.row(j);swarm_fit(j)=handler->local_evaluation(inv.data());}
    };
    evaluate_population();
    LLSO internal_opt;internal_opt.bestFit=swarm_fit.minCoeff();
    vector<MatrixXd> nei_buffers;nei_buffers.reserve(nei_num);
    for(int i=0;i<nei_num;++i)nei_buffers.emplace_back(swarmSize,dim);
    double best_inv_fit=DBL_MAX;int no_improve_count=0;
    bool stopping=false;
    while(true){
        // Preserve the original full iteration, including all internal steps.
        // Do not trim populations or steps to fit the remaining FE budget.
        if(!stopping){
            MatrixXd swarm_v=external_swarm_v.array();
            for(int i=0;i<interval;++i){
                internal_opt.step(&swarm_x,&swarm_v,swarm_fit);
                swarm_x=swarm_x.cwiseMin(ub).cwiseMax(lb);
                evaluate_population();internal_opt.update_performance(swarm_fit);
            }
        }
        // Phase A: pairwise stop handshake. Each active edge exchanges a control
        // message before the population transfer. No global synchronization is used.
        // Even a retiring rank participates in its final handshake.
        active=cdo::exchange_control(handler,nei_list,active,stopping);
        if(stopping)break;
        // Phase B: use persistent buffers; do not mutate either send or receive
        // storage or start another exchange until all requests complete.
        vector<MPI_Request> req(2*active.size(),MPI_REQUEST_NULL);
        for(size_t k=0;k<active.size();++k)
            handler->Message_Irecv(nei_buffers[active[k]].data(),swarmSize*dim,MPI_DOUBLE,nei_list[active[k]],cdo::TAG_SWARM,&req[k]);
        for(size_t k=0;k<active.size();++k)
            handler->Message_Isend(swarm_x.data(),swarmSize*dim,MPI_DOUBLE,nei_list[active[k]],cdo::TAG_SWARM,&req[active.size()+k],swarmSize);
        cdo::wait_all(req);
        // Original external learning formula.
        MatrixXd randmtx=(MatrixXd::Random(swarmSize,1).array()/2+0.5).replicate(1,dim);
        external_swarm_v=external_swarm_v.cwiseProduct(randmtx);
        for(int k:active)external_swarm_v+=(nei_buffers[k]-swarm_x)*nei_weight[k];
        swarm_x+=external_swarm_v;
        swarm_x=swarm_x.cwiseMin(ub).cwiseMax(lb);
        evaluate_population();
        if(swarm_fit.minCoeff()<best_inv_fit){best_inv_fit=swarm_fit.minCoeff();no_improve_count=0;}
        else ++no_improve_count;
        if(no_improve_count>no_improve_tolerant&&interval>2){--interval;no_improve_count=0;best_inv_fit=swarm_fit.minCoeff();}
        // Original stopping boundary: after internal learning, communication
        // and external learning. The last complete iteration may exceed MaxFEs.
        const bool budget_reached=handler->reachMaxEva();
        if(budget_reached||(!handler->budget_only()&&external_swarm_v.array().abs().sum()<termination_threshold))stopping=true;
    }
    VectorXd final_x=swarm_x.colwise().mean();
    handler->submit_final_solution(final_x.data());
}
