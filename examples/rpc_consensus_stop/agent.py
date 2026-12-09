"""Python conformance example for trusted consensus-or-FE termination."""
from cdo_agent import Agent

agent=Agent()
candidate=[0.0]*agent.dimension
round_id=0
while not agent.budget_reached:
    agent.evaluate(candidate)
    round_id+=1
    if agent.check_consensus(candidate,round_id):
        break
agent.finish(candidate)
