#ifndef BENCHMARKS_H
#define BENCHMARKS_H
#include <string>
#include <vector>
#include <cstdint>

// Trusted evaluator. Not exposed through the public agent header.
class Benchmarks {
    int n_, d_;
    double lo_, hi_, weight_;
    bool rotate_, shift_, hetero_;
    std::string base0_, base1_, id_;
    std::vector<std::vector<double>> A_, W_, R_;
    std::vector<double> shift_vector_;
    std::vector<double*> W_ptr_;
    std::vector<double> transformed(const double*) const;
    double raw_local(const double*, int) const;
    double raw_base(const double*, const std::string&, int) const;
    void validate_x(const double*) const;
    static std::vector<std::vector<double>> load_matrix(const std::string&, int, int);
public:
    const int max_eva_times;
    int eva_count = 0;
    bool reach_max_eva_times = false;
    explicit Benchmarks(std::string ID, int max_eva_times=3000000);
    ~Benchmarks() = default;
    Benchmarks(const Benchmarks&) = delete;
    Benchmarks& operator=(const Benchmarks&) = delete;
    double global_eva(const double*) const;
    double global_mean_of_locals(const double*) const;
    double local_eva(const double*, int);
    double getMinX() const {return lo_;}
    double getMaxX() const {return hi_;}
    int getNodeNum() const {return n_;}
    int getDimension() const {return d_;}
    // Diagnostic only: may be negative after a complete iteration.
    int remaining() const {return max_eva_times-eva_count;}
    bool reachMaxEva();
    double** getNetworkGraph() {return W_ptr_.data();}
    std::vector<int> getNeighbors(int) const;
};
#endif
