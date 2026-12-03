# C++ SDK — participant guide (v0.6.2)

The C++17 SDK implements the same cdo.agent.jsonl.v1 protocol as Python.
There is no separate evaluator, MPI rank API, global oracle or free
communication mechanism for C++ submissions. All optimization state is local.

## Submission

    submission/
      submission.json
      agent.cpp
      optional local headers and source files

    {
      "schema": "cdo.submission.v1",
      "api": "cdo.agent.jsonl.v1",
      "algorithm_id": "my_cpp_optimizer",
      "language": "cpp",
      "sources": ["agent.cpp"]
    }

Sources may be relative .cpp, .cc or .cxx files under the submission
directory, with safe path components, up to 128 distinct sources. Include
local headers in the package. A single main() must exist. The organizer
provides the SDK header, C++17 compiler, Eigen and nlohmann/json. No custom
flags, prebuilt executables, dependencies, MPI or launch commands are
accepted by the isolated launcher. Use the SDK via:

    #include "cdo_agent.hpp"
    #include <random>
    #include <limits>

    int main() {
        cdo::Agent agent;
        std::mt19937_64 rng(agent.seed);
        std::uniform_real_distribution<double> sample(
            agent.lower_bound, agent.upper_bound);
        cdo::Vector best(agent.dimension);
        double best_f = std::numeric_limits<double>::infinity();
        while (!agent.budget_reached()) {
            cdo::Population points(7, cdo::Vector(agent.dimension));
            for (auto& x : points)
                for (auto& v : x) v = sample(rng);
            auto values = agent.evaluate_batch(points);
            for (size_t i=0; i<points.size(); ++i)
                if (values[i] < best_f) {
                    best_f=values[i]; best=points[i];
                }
        }
        agent.finish(best);
    }

This is only a no-communication example. stdout is reserved for JSONL;
use std::cerr for debug logs. A protocol error terminates the run. Finish
once, then return 0. C++ and Python random-number generators are not
necessarily identical, even with the same seed.

## API

| C++ | Python equivalent | Meaning |
| --- | --- | --- |
| cdo::Vector | numeric sequence | vector<double> |
| cdo::Population | sequence of vectors | vector<vector<double>> |
| node_id, node_count, dimension | same | local metadata |
| lower_bound, upper_bound | same | inclusive search bounds |
| neighbors, weights | same | local neighbor IDs and weights |
| seed, max_fes, fes, termination | same | budget and seed |
| sent_events, sent_individuals | same | server-reported counts |
| budget_reached() | budget_reached | soft budget threshold |
| evaluate(x) | evaluate(x) | one local objective evaluation |
| evaluate_batch(points) | evaluate_batch(points) | batch local oracle |
| status() | status() | JSON object with counters |
| send_vectors(peer, points, tag) | send_vectors | returns bool |
| send_scalar(peer, value, tag) | send_scalar | returns bool |
| receive(peer, tag, block) | receive | ReceiveResult |
| poll(peer, tag) | poll | nonblocking ReceiveResult |
| finish(x) | finish(x) | submit final local decision |

ReceiveResult has optional<Message> message and bool closed. Message has
sender, tag, kind, vectors, and optional<double> value. Check message
presence before accessing it. Use std::nullopt for an unrestricted peer
or tag. All communication rules and costs in PARTICIPANT_GUIDE.md apply.

Example neighbor exchange:

    for (int peer : agent.neighbors)
        agent.send_vectors(peer, {best}, 42);
    for (int peer : agent.neighbors) {
        auto r = agent.receive(peer, 42);
        if (r.message && r.message->kind=="vectors") {
            const auto& points=r.message->vectors;
            // Use points in your algorithm.
        }
    }

Large populations should avoid an unbounded all-send burst. Respect the
frame and mailbox limits and match receive tags to sent messages.

## Local testing

    docker build -f docker/agent-cpp.Dockerfile -t cdo-agent-cpp:0.6.2 .
    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/rpc_competition.py --submission examples/rpc_cpp_search --plan test_plans/rpc_docker_acceptance.json --output work/cpp-result

The process backend can be used only for trusted local debugging after
installing g++, nlohmann-json3-dev and libeigen3-dev on the host. The
default Docker mode compiles inside a restricted container, then runs the
executable inside one separate restricted container per node. No private
benchmark data is mounted into the build or runtime containers.

Compiler stdout/stderr is captured in compile.log. Source staging,
compile-time resource limits, runtime memory, timeouts and output format
are described in the main guide. The organizer will freeze exact compiler
and dependency image digests before formal release.

## Binary mode

The v0.6.1 SDK automatically selects the organizer-specified codec from
CDO_TRANSPORT. The C++ public methods and manifest do not change.
Use --transport binary on the organizer test command to select the new
codec. stdout is reserved for the selected protocol. See
[BINARY_TRANSPORT.md](BINARY_TRANSPORT.md) for frame format and limits.

## Optional direct channel

Use `--channel unix` with `--transport binary` in the isolated Docker backend to test V0.6.2. The organizer's launcher redirects the standard streams to a node-specific Unix socket; the C++ header and the submission contract require no changes. Do not open additional sockets. This channel is experimental until accepted; see [DIRECT_CHANNEL.md](DIRECT_CHANNEL.md).
