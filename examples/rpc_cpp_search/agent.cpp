// Cross-language conformance fixture; not a competitive baseline.
#include "cdo_agent.hpp"
#include <cmath>
#include <stdexcept>
int main(){
    cdo::Agent a;
    cdo::Vector x(a.dimension,0.0),y(a.dimension,0.0);
    for(int j=0;j<a.dimension;++j) x[j]=(a.node_id%7)-3;
    for(int j=0;j<a.dimension;++j) y[j]=x[j]+1.0;
    int tag=0;
    while(!a.budget_reached()){
        auto f=a.evaluate_batch({x,y,x,y,x});
        if(f.size()!=5 || f[0]!=f[2] || f[0]!=f[4] || f[1]!=f[3]) throw std::runtime_error("Evaluation mismatch");
        for(int peer:a.neighbors){
            if(!a.send_vectors(peer,{x,y},tag) || !a.send_scalar(peer,double(a.node_id),tag+1)) throw std::runtime_error("Unexpected closed peer");
        }
        for(int peer:a.neighbors){
            auto r=a.receive(peer,tag);
            if(!r.message || r.message->sender!=peer || r.message->kind!="vectors" || r.message->vectors.size()!=2 ||
                r.message->vectors[0]!=cdo::Vector(a.dimension,double(peer%7-3)) ||
                r.message->vectors[1]!=cdo::Vector(a.dimension,double(peer%7-2))) throw std::runtime_error("Vector mismatch");
            auto s=a.receive(peer,tag+1);
            if(!s.message || s.message->kind!="scalar" || !s.message->value || *s.message->value!=peer) throw std::runtime_error("Scalar mismatch");
        }
        tag+=2;
    }
    a.finish(x);
}
