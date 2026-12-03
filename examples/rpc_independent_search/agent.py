"""A deliberately simple no-communication SDK example."""
import random
from cdo_agent import Agent

agent=Agent()
rng=random.Random(agent.seed)
best=None
best_f=float('inf')
while not agent.budget_reached:
    points=[[rng.uniform(agent.lower_bound,agent.upper_bound) for _ in range(agent.dimension)] for _ in range(7)]
    for x,f in zip(points,agent.evaluate_batch(points)):
        if f<best_f:
            best,best_f=x,f
agent.finish(best)
