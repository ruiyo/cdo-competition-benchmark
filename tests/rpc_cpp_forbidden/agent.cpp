#include "cdo_agent.hpp"
#include <algorithm>
int main(){
    cdo::Agent a; cdo::Vector x(a.dimension,0);
    a.evaluate(x);
    if(a.node_id==0){
        for(int j=1;j<a.node_count;++j)
            if(std::find(a.neighbors.begin(),a.neighbors.end(),j)==a.neighbors.end()){
                a.send_vectors(j,{x});break;
            }
    }
    a.finish(x);
}
