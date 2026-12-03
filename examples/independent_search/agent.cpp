// Interface example, not a competitive baseline. Uses no communication.
#include "framework.h"
#include <cstdlib>
#include <limits>
#include <vector>

void agent_function(Framework* h){
    const int d=h->get_problem_dim();
    std::vector<double> best(d),candidate(d);
    double best_value=std::numeric_limits<double>::infinity();
    do {
        for(int k=0;k<7;++k){
            for(double& v:candidate) v=h->get_lower_bound()+(h->get_upper_bound()-h->get_lower_bound())*(double(std::rand())/RAND_MAX);
            double f=h->local_evaluation(candidate.data());
            if(f<best_value){best_value=f;best=candidate;}
        }
    }while(!h->reachMaxEva());
    h->submit_final_solution(best.data());
}
