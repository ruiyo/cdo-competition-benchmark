// Cross-check the Python local oracle against the native 2025 implementation.
#include "../Benchmarks/Benchmarks.h"
#include <iostream>
#include <iomanip>
#include <vector>
#include <cmath>
#include <string>
int main(){
    std::cout<<std::setprecision(17);
    for(const char* id: {"F1","F9","F17","F25","F11"}){
        Benchmarks p(id);
        const int d=p.getDimension();
        for(int k=0;k<3;++k){
            std::vector<double> x(d);
            for(int j=0;j<d;++j)x[j]=k==0?0.0:k==1?80.0*std::sin(j*1.23+.3):p.getMinX();
            for(int i=0;i<p.getNodeNum();++i)
                std::cout<<id<<','<<k<<','<<i<<','<<p.local_eva(x.data(),i)<<'\n';
        }
    }
}
