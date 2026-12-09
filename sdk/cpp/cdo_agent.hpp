#pragma once
// Header-only C++17 participant SDK. No MPI or organizer-side data dependency.
#include <nlohmann/json.hpp>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <limits>
#include <utility>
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
    bool consensus_stop_=false;
    std::uint64_t consensus_round_=0;
    static constexpr std::size_t MAX_FRAME=2*1024*1024, MAX_META=65536, MAX_BATCH=2048;
    const bool binary_=[]{const char* e=std::getenv("CDO_TRANSPORT"); return e && std::string(e)=="binary";}();
    static void put_u32(std::string& s,std::uint32_t x){
        for(int i=0;i<4;++i)s.push_back(static_cast<char>((x>>(8*i))&255));
    }
    static std::uint32_t get_u32(const std::string& s,size_t offset){
        std::uint32_t x=0;for(int i=0;i<4;++i)x|=std::uint32_t(static_cast<unsigned char>(s.at(offset+i)))<<(8*i);
        return x;
    }
    static std::string read_exact(size_t n){
        std::string s(n,'\0');
        if(n && !std::cin.read(s.data(),static_cast<std::streamsize>(n)))
            throw std::runtime_error("Incomplete binary frame");
        return s;
    }
    static void append_double(std::string& s,double x){
        static_assert(sizeof(double)==8 && std::numeric_limits<double>::is_iec559,"IEEE754 binary64 required");
        if(!std::isfinite(x))throw std::runtime_error("Non-finite numeric payload");
        std::uint64_t u;std::memcpy(&u,&x,8);
        for(int i=0;i<8;++i)s.push_back(static_cast<char>((u>>(8*i))&255));
    }
    static double get_double(const std::string& s,size_t offset){
        std::uint64_t u=0;for(int i=0;i<8;++i)u|=std::uint64_t(static_cast<unsigned char>(s.at(offset+i)))<<(8*i);
        double x;std::memcpy(&x,&u,8);
        if(!std::isfinite(x))throw std::runtime_error("Non-finite binary response");
        return x;
    }
    static size_t shape_count(const std::vector<size_t>& shape){
        if(shape.empty()||shape.size()>2||(shape.size()==2&&shape[0]>MAX_BATCH))
            throw std::runtime_error("Invalid binary shape");
        size_t count=1;
        for(size_t k:shape){
            if(!k||k>(MAX_FRAME/8)/count)throw std::runtime_error("Binary shape exceeds limit");
            count*=k;
        }
        return count;
    }
    Json exchange_binary(Json meta,const std::string& field,const std::vector<size_t>& shape,const std::string& payload){
        if(!field.empty()){
            if(shape_count(shape)*8!=payload.size())throw std::runtime_error("Invalid binary payload length");
            meta["_f64"]={{"field",field},{"shape",shape}};
        }
        auto raw=meta.dump();
        if(raw.empty()||raw.size()>MAX_META||12+raw.size()+payload.size()>MAX_FRAME)
            throw std::runtime_error("Binary frame exceeds limit");
        std::string header="CDO1";put_u32(header,static_cast<std::uint32_t>(raw.size()));put_u32(header,static_cast<std::uint32_t>(payload.size()));
        std::cout.write(header.data(),header.size());std::cout.write(raw.data(),raw.size());
        std::cout.write(payload.data(),payload.size());std::cout.flush();
        auto h=read_exact(12);
        if(h.substr(0,4)!="CDO1")throw std::runtime_error("Invalid binary magic");
        auto m=get_u32(h,4),p=get_u32(h,8);
        if(!m||m>MAX_META||12+std::uint64_t(m)+p>MAX_FRAME)throw std::runtime_error("Binary frame exceeds limit");
        auto response=Json::parse(read_exact(m));
        auto data=read_exact(p);
        if(response.contains("_f64")){
            auto spec=response.at("_f64");response.erase("_f64");
            auto f=spec.at("field").get<std::string>();
            auto dims=spec.at("shape").get<std::vector<size_t>>();
            size_t count=shape_count(dims);
            if(count*8!=data.size()||!response.at("ok").get<bool>())throw std::runtime_error("Invalid binary response");
            auto& result=response.at("result");
            if(f=="values"&&dims.size()==1&&!result.contains("values")){
                std::vector<double> values(count);
                for(size_t i=0;i<count;++i)values[i]=get_double(data,8*i);
                result["values"]=std::move(values);
            }else if(f=="message.vectors"&&dims.size()==2&&dims[1]==static_cast<size_t>(dimension)){
                auto& msg=result.at("message");
                if(msg.at("kind")!="vectors"||msg.contains("vectors"))throw std::runtime_error("Invalid binary message");
                Population values(dims[0],Vector(dims[1]));
                size_t i=0;for(auto& row:values)for(auto& v:row)v=get_double(data,8*i++);
                msg["vectors"]=std::move(values);
            }else throw std::runtime_error("Unexpected binary response array");
        }else if(p)throw std::runtime_error("Unexpected binary payload");
        return response;
    }
    Json call(const char* op, Json args=Json::object(),const std::string& field="",const std::vector<size_t>& shape={},const std::string& payload="") {
        if(finished_) throw std::runtime_error("Agent has finished");
        args["id"]=++request_id_;
        args["op"]=op;
        Json response;
        if(binary_)response=exchange_binary(std::move(args),field,shape,payload);
        else{
            std::cout<<args.dump()<<'\n'<<std::flush;
            std::string line;
            if(!std::getline(std::cin,line)) throw std::runtime_error("Evaluator closed connection");
            response=Json::parse(line);
        }
        if(response.at("id").get<std::uint64_t>()!=request_id_) throw std::runtime_error("Response ID mismatch");
        if(!response.at("ok").get<bool>()) throw std::runtime_error(response.value("error","Protocol error"));
        auto result=response.at("result");
        if(result.contains("fes")) fes=result.at("fes").get<std::uint64_t>();
        if(result.contains("sent_events")) sent_events=result.at("sent_events").get<std::uint64_t>();
        if(result.contains("sent_individuals")) sent_individuals=result.at("sent_individuals").get<std::uint64_t>();
        return result;
    }
    Json call_population(const char* op,Json args,const std::string& field,const Population& points){
        if(!binary_){args[field]=points;return call(op,std::move(args));}
        const std::vector<size_t> shape{points.size(),static_cast<size_t>(dimension)};
        std::string data;data.reserve(8*shape_count(shape));
        for(const auto& row:points){
            if(row.size()!=static_cast<size_t>(dimension))throw std::runtime_error("Invalid vector dimension");
            for(double v:row)append_double(data,v);
        }
        return call(op,std::move(args),field,shape,data);
    }
public:
    int node_id=0,node_count=0,dimension=0;
    double lower_bound=0,upper_bound=0;
    std::vector<int> neighbors;
    std::map<int,double> weights;
    std::uint64_t seed=0,max_fes=0,fes=0,sent_events=0,sent_individuals=0;
    std::string termination;
    double consensus_tolerance=0.0;
    int consensus_stable_window=0;
    Agent() {
        auto r=call("hello");
        if(r.at("api")!="cdo.agent.jsonl.v1") throw std::runtime_error("Unsupported API");
        node_id=r.at("node_id").get<int>(); node_count=r.at("node_count").get<int>();
        dimension=r.at("dimension").get<int>();
        lower_bound=r.at("lower_bound").get<double>(); upper_bound=r.at("upper_bound").get<double>();
        seed=r.at("seed").get<std::uint64_t>(); max_fes=r.at("max_fes").get<std::uint64_t>();
        termination=r.at("termination").get<std::string>();
        if(termination=="consensus_or_budget"){
            consensus_tolerance=r.at("consensus_tolerance").get<double>();
            consensus_stable_window=r.at("consensus_stable_window").get<int>();
        }
        for(const auto& x:r.at("neighbors")){
            int j=x.at("id").get<int>(); neighbors.push_back(j);
            weights.emplace(j,x.at("weight").get<double>());
        }
    }
    Agent(const Agent&)=delete;
    Agent& operator=(const Agent&)=delete;
    bool budget_reached() const {return fes>=max_fes || consensus_stop_;}
    Json status(){return call("status");}
    bool check_consensus(const Vector& x,std::uint64_t round){
        if(termination!="consensus_or_budget")return false;
        if(round==0||round!=consensus_round_+1)throw std::runtime_error("Consensus round must increase sequentially");
        if(x.size()!=static_cast<size_t>(dimension))throw std::runtime_error("Invalid consensus vector dimension");
        Json result;
        if(binary_){
            std::string data;data.reserve(8*x.size());for(double v:x)append_double(data,v);
            result=call("consensus_check",{{"round",round}},"x",{x.size()},data);
        }else result=call("consensus_check",{{"round",round},{"x",x}});
        consensus_round_=round;
        consensus_stop_=result.at("stop").get<bool>();
        return consensus_stop_;
    }
    std::vector<double> evaluate_batch(const Population& points){
        return call_population("evaluate",Json::object(),"points",points).at("values").get<std::vector<double>>();
    }
    double evaluate(const Vector& x){return evaluate_batch(Population{x}).at(0);}
    bool send_vectors(int peer,const Population& points,int tag=0){
        return call_population("send_vectors",{{"peer",peer},{"tag",tag}},"vectors",points).at("delivered").get<bool>();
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
    void finish(const Vector& x){
        if(binary_){
            if(x.size()!=static_cast<size_t>(dimension))throw std::runtime_error("Invalid final dimension");
            std::string data;data.reserve(8*x.size());for(double v:x)append_double(data,v);
            call("finish",Json::object(),"x",{x.size()},data);
        }else call("finish",{{"x",x}});
        finished_=true;
    }
};
}
