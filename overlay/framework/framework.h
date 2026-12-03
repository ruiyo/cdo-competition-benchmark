#ifndef FRAMEWORK_H
#define FRAMEWORK_H
#include <string>
#include <vector>
#include <memory>
#include <cstdint>
#include <mpi.h>
using std::string;
using std::vector;
class Benchmarks;

class Framework {
    int agent_id;
    vector<int> neighbor_id;
    std::uint64_t commu_messages=0, commu_population=0, control_messages=0;
    std::unique_ptr<Benchmarks> pFunc;
    vector<double> final_solution;
    bool submitted=false, budget_only_=false;
    void check_neighbor(int) const;
    void check_message(int,MPI_Datatype) const;
    void check_population_count(int count,int population_count) const;
    void account(int population_count);
    void account_control();
public:
    Framework(int, string, int max_fes=3000000, bool budget_only=false);
    ~Framework();
    Framework(const Framework&)=delete;
    Framework& operator=(const Framework&)=delete;
    int get_self_id() const {return agent_id;}
    vector<int> get_neighbor_id() const {return neighbor_id;}
    int get_agent_num() const;
    int get_problem_dim() const;
    double get_lower_bound() const;
    double get_upper_bound() const;
    double local_evaluation(const double*);
    vector<double> get_adjacent_weights() const;
    // population_count counts individuals, not coordinates. A scalar-only
    // algorithm message has population_count=0 and costs one event.
    int Message_Send(void*,int,MPI_Datatype,int,int,int population_count=0);
    int Message_Recv(void*,int,MPI_Datatype,int,int,MPI_Status*);
    int Message_Isend(void*,int,MPI_Datatype,int,int,MPI_Request*,int population_count=0);
    // Engineering-only retirement handshake; audited separately from score.
    int Control_Isend(void*,int,MPI_Datatype,int,int,MPI_Request*);
    int Message_Irecv(void*,int,MPI_Datatype,int,int,MPI_Request*);
    void submit_final_solution(const double*);
    std::uint64_t get_commu_cost() const {return commu_messages+commu_population;}
    std::uint64_t get_commu_messages() const {return commu_messages;}
    std::uint64_t get_commu_population() const {return commu_population;}
    std::uint64_t get_control_messages() const {return control_messages;}
    int get_fes() const;
    int get_remaining_fes() const;
    bool reachMaxEva();
    bool budget_only() const {return budget_only_;}
    bool has_final_solution() const {return submitted;}
    const vector<double>& get_final_solution() const {return final_solution;}
};
void cdo_mpi_check(int rc,const char* call);
#endif
