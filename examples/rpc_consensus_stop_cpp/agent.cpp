#include "cdo_agent.hpp"
int main(){
    cdo::Agent agent;
    cdo::Vector candidate(static_cast<std::size_t>(agent.dimension),0.0);
    std::uint64_t round=0;
    while(!agent.budget_reached()){
        agent.evaluate(candidate);
        if(agent.check_consensus(candidate,++round))break;
    }
    agent.finish(candidate);
    return 0;
}
