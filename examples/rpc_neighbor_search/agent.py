"""Simple peer learning example; not a competitive baseline."""
import random
from cdo_agent import Agent

agent=Agent()
rng=random.Random(agent.seed)
def sample():
    return [rng.uniform(agent.lower_bound,agent.upper_bound) for _ in range(agent.dimension)]
best=sample()
best_f=agent.evaluate(best)
round_id=0
while not agent.budget_reached:
    points=[sample(),sample()]
    for x,f in zip(points,agent.evaluate_batch(points)):
        if f<best_f:
            best,best_f=x,f
    for peer in agent.neighbors:
        agent.send_vectors(peer,[best],tag=round_id)
    candidates=[best]
    for peer in agent.neighbors:
        response=agent.receive(peer=peer,tag=round_id)
        if response['message'] is not None:
            candidates.extend(response['message']['vectors'])
    center=[sum(x[j] for x in candidates)/len(candidates) for j in range(agent.dimension)]
    center=[max(agent.lower_bound,min(agent.upper_bound,x)) for x in center]
    f=agent.evaluate(center)
    if f<best_f:
        best,best_f=center,f
    round_id+=1
agent.finish(best)
