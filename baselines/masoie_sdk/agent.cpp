/*
 MASOIE compatibility adapter for the standard agent SDK.
 Based on the original pinned upstream LLSO and v0.2 MPI compatibility variant.
 DOI: 10.1109/TEVC.2024.3380436.
 No evaluator access, no special communication accounting, no MPI.
 Pairwise ordered exchanges and broker retirement replace the native handshake.
*/
#include "cdo_agent.hpp"
#include "internal_optimizer.h"
#include <Eigen/Dense>
#include <algorithm>
#include <cstdlib>
#include <limits>
#include <stdexcept>
using Eigen::MatrixXd;
using Eigen::VectorXd;

namespace {
constexpr int swarm_size=300;
constexpr int initial_interval=4;
constexpr int no_improve_tolerant=10;
constexpr double termination_threshold=1e-5;
cdo::Population pack(const MatrixXd& x){
    cdo::Population p(x.rows(),cdo::Vector(x.cols()));
    for(Eigen::Index i=0;i<x.rows();++i)
        for(Eigen::Index j=0;j<x.cols();++j) p[i][j]=x(i,j);
    return p;
}
MatrixXd unpack(const cdo::Message& m,int dim){
    if(m.kind!="vectors"||m.vectors.size()!=swarm_size)
        throw std::runtime_error("Unexpected swarm message");
    MatrixXd x(swarm_size,dim);
    for(int i=0;i<swarm_size;++i){
        if(m.vectors[i].size()!=static_cast<size_t>(dim)) throw std::runtime_error("Unexpected swarm dimension");
        for(int j=0;j<dim;++j)x(i,j)=m.vectors[i][j];
    }
    return x;
}
}

int main(){
    cdo::Agent a;
    // Same low-32-bit rank seed as the v0.2 native harness.
    std::srand(static_cast<unsigned int>(a.seed));
    const int d=a.dimension;
    const double lb=a.lower_bound,ub=a.upper_bound;
    auto active=a.neighbors;
    std::sort(active.begin(),active.end());
    int interval=initial_interval;
    MatrixXd x=(MatrixXd::Random(swarm_size,d).array()/2+0.5).array()*(ub-lb)+lb;
    MatrixXd external_v=MatrixXd::Zero(swarm_size,d);
    VectorXd fit(swarm_size);
    auto evaluate_population=[&](){
        auto values=a.evaluate_batch(pack(x));
        if(values.size()!=swarm_size)throw std::runtime_error("Wrong evaluation batch");
        for(int i=0;i<swarm_size;++i)fit(i)=values[i];
    };
    evaluate_population();
    LLSO internal;
    internal.bestFit=fit.minCoeff();
    double best_inv_fit=std::numeric_limits<double>::max();
    int no_improve_count=0,round=0;
    while(true){
        MatrixXd swarm_v=external_v;
        for(int i=0;i<interval;++i){
            internal.step(&x,&swarm_v,fit);
            x=x.cwiseMin(ub).cwiseMax(lb);
            evaluate_population();
            internal.update_performance(fit);
        }
        auto population=pack(x);
        // Local pairwise edge order (lexicographic undirected edges) prevents
        // a large all-send burst. Each active edge exchanges exactly one swarm
        // per direction per round; a finished neighbor closes its endpoint.
        std::vector<std::pair<int,MatrixXd>> received;
        std::vector<int> next;
        for(int peer:active){
            cdo::ReceiveResult r{std::nullopt,false};
            if(a.node_id<peer){
                a.send_vectors(peer,population,round);
                r=a.receive(peer,round);
            } else {
                r=a.receive(peer,round);
                if(r.message) a.send_vectors(peer,population,round);
            }
            if(r.message) received.emplace_back(peer,unpack(*r.message,d));
            if(!r.closed) next.push_back(peer);
        }
        active.swap(next);
        MatrixXd randmtx=(MatrixXd::Random(swarm_size,1).array()/2+0.5).replicate(1,d);
        external_v=external_v.cwiseProduct(randmtx);
        for(const auto& entry:received)external_v+=(entry.second-x)*a.weights.at(entry.first);
        x+=external_v;
        x=x.cwiseMin(ub).cwiseMax(lb);
        evaluate_population();
        if(fit.minCoeff()<best_inv_fit){best_inv_fit=fit.minCoeff();no_improve_count=0;}
        else ++no_improve_count;
        if(no_improve_count>no_improve_tolerant&&interval>2){
            --interval;no_improve_count=0;best_inv_fit=fit.minCoeff();
        }
        ++round;
        if(a.budget_reached()||(a.termination=="natural"&&external_v.array().abs().sum()<termination_threshold))break;
    }
    VectorXd center=x.colwise().mean();
    a.finish(cdo::Vector(center.data(),center.data()+center.size()));
}
