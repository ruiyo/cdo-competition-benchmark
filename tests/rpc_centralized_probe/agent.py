from cdo_agent import Agent

a=Agent()
x=[0.0]*a.dimension
a.evaluate(x)

# Deliberate leader-style pattern used only to test the manual-review signal.
if a.node_id == 0:
    for peer in a.neighbors:
        a.send_scalar(peer,0.0,tag=73)
    for peer in a.neighbors:
        a.receive(peer=peer,tag=73,block=True)
else:
    if 0 in a.neighbors:
        a.send_scalar(0,float(a.node_id),tag=73)
        a.receive(peer=0,tag=73,block=True)

while not a.budget_reached:
    a.evaluate(x)
a.finish(x)
