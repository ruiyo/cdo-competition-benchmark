#pragma once
// Header-only C++17 participant SDK. No MPI or organizer-side data dependency.
#include <nlohmann/json.hpp>
#include <cstdint>
#include <iostream>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace cdo {
using Vector = std::vector<double>;
using Population = std::vector<Vector>;
using Json = nlohmann::json;
struct Message {
    int sender, tag;
    std::string kind;
    Population vectors;
    std::optional<double> value;
};
struct ReceiveResult {
    std::optional<Message> message;
    bool closed;
};

class Agent {
    std::uint64_t request_id_=0;
    bool finished_=false;
    Json call(const char* op, Json args=Json::object()) {
        if(finished_) throw std::runtime_error("Agent has finished");
        args["id"]=++request_id_;
        args["op"]=op;
        std::cout<<args.dump()<<'\n'<<std::flush;
        std::string line;
        if(!std::getline(std::cin,line)) throw std::runtime_error("Evaluator closed connection");
        auto response=Json::parse(line);
        if(response.at("id").get<std::uint64_t>()!=request_id_) throw std::runtime_error("Response ID mismatch");
        if(!response.at("ok").get<bool>()) throw std::runtime_error(response.value("error","Protocol error"));
        auto result=response.at("result");
        if(result.contains("fes")) fes=result.at("fes").get<std::uint64_t>();
        if(result.contains("sent_events")) sent_events=result.at("sent_events").get<std::uint64_t>();
        if(result.contains("sent_individuals")) sent_individuals=result.at("sent_individuals").get<std::uint64_t>();
        return result;
    }
public:
    int node_id=0,node_count=0,dimension=0;
    double lower_bound=0,upper_bound=0;
    std::vector<int> neighbors;
    std::map<int,double> weights;
    std::uint64_t seed=0,max_fes=0,fes=0,sent_events=0,sent_individuals=0;
    std::string termination;
    Agent() {
        auto r=call("hello");
        if(r.at("api")!="cdo.agent.jsonl.v1") throw std::runtime_error("Unsupported API");
        node_id=r.at("node_id").get<int>(); node_count=r.at("node_count").get<int>();
        dimension=r.at("dimension").get<int>();
        lower_bound=r.at("lower_bound").get<double>(); upper_bound=r.at("upper_bound").get<double>();
        seed=r.at("seed").get<std::uint64_t>(); max_fes=r.at("max_fes").get<std::uint64_t>();
        termination=r.at("termination").get<std::string>();
        for(const auto& x:r.at("neighbors")){
            int j=x.at("id").get<int>(); neighbors.push_back(j);
            weights.emplace(j,x.at("weight").get<double>());
        }
    }
    Agent(const Agent&)=delete;
    Agent& operator=(const Agent&)=delete;
    bool budget_reached() const {return fes>=max_fes;}
    Json status(){return call("status");}
    std::vector<double> evaluate_batch(const Population& points){
        return call("evaluate",{{"points",points}}).at("values").get<std::vector<double>>();
    }
    double evaluate(const Vector& x){return evaluate_batch(Population{x}).at(0);}
    bool send_vectors(int peer,const Population& points,int tag=0){
        return call("send_vectors",{{"peer",peer},{"tag",tag},{"vectors",points}}).at("delivered").get<bool>();
    }
    bool send_scalar(int peer,double value,int tag=0){
        return call("send_scalar",{{"peer",peer},{"tag",tag},{"value",value}}).at("delivered").get<bool>();
    }
    ReceiveResult receive(std::optional<int> peer=std::nullopt,std::optional<int> tag=std::nullopt,bool block=true){
        auto r=call("receive",{{"peer",peer?Json(*peer):Json(nullptr)},{"tag",tag?Json(*tag):Json(nullptr)},{"block",block}});
        ReceiveResult result{std::nullopt,r.at("closed").get<bool>()};
        if(!r.at("message").is_null()){
            auto m=r.at("message");
            Message msg{m.at("sender").get<int>(),m.at("tag").get<int>(),m.at("kind").get<std::string>(),{},std::nullopt};
            if(msg.kind=="vectors") msg.vectors=m.at("vectors").get<Population>();
            else if(msg.kind=="scalar") msg.value=m.at("value").get<double>();
            else throw std::runtime_error("Unknown message kind");
            result.message=std::move(msg);
        }
        return result;
    }
    ReceiveResult poll(std::optional<int> peer=std::nullopt,std::optional<int> tag=std::nullopt){return receive(peer,tag,false);}
    void finish(const Vector& x){call("finish",{{"x",x}});finished_=true;}
};
}
