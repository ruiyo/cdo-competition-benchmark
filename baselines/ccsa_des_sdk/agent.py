"""Node-local port of recovered CCSA-DES v3 paper reconstruction.

Original code: cdo_baselines_v3_colab.zip/cdo_baselines_v3_colab/
cdo_baselines/algorithms/ccsa_des.py. See baselines/README.md.
Only the public SDK is used. No global state or global stopping oracle.
"""
import math
import numpy as np
from cdo_agent import Agent

OFFSPRING=34
ELITES=17
INTERVAL=5
SIGMA0=1e-6
R1=0.01
R2=0.001
BETA=0.97
SIGMA_MIN=1e-12

def run(a, exact_budget=False):
    d=a.dimension
    rng=np.random.RandomState(a.seed & 0xffffffff)
    clip=lambda x: np.clip(x,a.lower_bound,a.upper_bound)
    x=clip(np.zeros(d))
    sigma=SIGMA0
    g=np.zeros(d)
    raw_w=np.log(ELITES+0.5)-np.log(np.arange(1,ELITES+1))
    w=raw_w/raw_w.sum()
    mu_eff=float(raw_w.sum()**2/np.sum(raw_w**2))
    cs=(mu_eff+2.0)/(d+mu_eff+5.0)
    expected=math.sqrt(d)*(1-1/(4*d)+1/(21*d*d))
    sigma_max=max(a.upper_bound-a.lower_bound,1.0)*10.0
    peers=tuple(sorted(a.neighbors))
    # Original W is row stochastic; only local weights are needed.
    self_weight=max(0.0,1.0-sum(a.weights.values()))
    est=max(1,a.max_fes//(INTERVAL*OFFSPRING+2))
    round_id=0

    def exchange(points,tag):
        sent={j:a.send_vectors(j,points,tag=tag) for j in peers}
        received={}
        for j in peers:
            r=a.receive(peer=j,tag=tag)
            m=r["message"]
            if m is not None:
                if m["kind"]!="vectors" or len(m["vectors"])!=len(points):
                    raise RuntimeError("Unexpected CCSA-DES message")
                received[j]=np.asarray(m["vectors"],dtype=float)
        return received

    def local_step(x,sigma,p,g_prev,count):
        # Identical full-size update; only the final partial batch changes
        # the number of offspring and renormalizes the available elite weights.
        z=rng.normal(size=(count,d))
        y=np.asarray(a.evaluate_batch(clip(x[None,:]+sigma*z)))
        k=min(ELITES,count)
        if k==ELITES:
            wk,mue,ck=w,mu_eff,cs
        else:
            weights=np.log(k+0.5)-np.log(np.arange(1,k+1))
            wk=weights/weights.sum()
            mue=float(weights.sum()**2/np.sum(weights**2))
            ck=(mue+2.0)/(d+mue+5.0)
        z_sel=z[np.argsort(y)[:k]]
        delta=sigma*np.sum(wk[:,None]*z_sel,axis=0)
        x=clip(x+delta)
        p=(1-ck)*p+math.sqrt(ck*(2-ck)*mue)*(delta/max(sigma,SIGMA_MIN))
        local_signal=np.linalg.norm(p)/max(expected,1e-12)-1
        neighbor_signal=np.linalg.norm(g_prev)-1
        tau=1.0 if local_signal*neighbor_signal>0 else 0.0
        sigma=float(np.clip(sigma*math.exp(tau*R1*local_signal),SIGMA_MIN,sigma_max))
        return x,sigma,p

    while not a.budget_reached:
        if exact_budget and a.max_fes-a.fes < INTERVAL*OFFSPRING+2:
            # Complete only local ES updates in the terminal tail. Do not
            # initiate a two-message consensus/gradient exchange without its
            # two reserved FEs. All nodes have the same FE schedule.
            p=np.zeros(d)
            g_prev=g.copy()
            while not a.budget_reached:
                count=min(OFFSPRING,a.max_fes-a.fes)
                x,sigma,p=local_step(x,sigma,p,g_prev,count)
            break
        p=np.zeros(d)
        g_prev=g.copy()
        # Original local ES and inner cumulative-step adaptation (Eq. 9).
        for _ in range(INTERVAL):
            x,sigma,p=local_step(x,sigma,p,g_prev,OFFSPRING)

        # Eq. (7): the two pre-exchange vectors are available together.
        # Eq. (5) gradient depends on this exchange, so it needs a second send.
        phase1=exchange([x,g_prev],2*round_id)
        x_post=self_weight*x
        g_diffused=self_weight*g_prev
        # All nodes use the same fixed full-round FE policy. Missing peer
        # messages indicate retirement, not an invitation to query the oracle.
        for j in peers:
            if j in phase1:
                x_post+=a.weights[j]*phase1[j][0]
                g_diffused+=a.weights[j]*phase1[j][1]
            else:
                x_post+=a.weights[j]*x
                g_diffused+=a.weights[j]*g_prev
        x_post=clip(x_post)
        f_old,f_new=a.evaluate_batch([x,x_post])
        dx=x_post-x
        denom=float(np.dot(dx,dx))
        grad=((f_new-f_old)/denom)*dx if denom>1e-24 else np.zeros(d)
        phase2=exchange([grad],2*round_id+1)
        gsum=grad.copy()
        for j in peers:
            if j in phase2: gsum+=phase2[j][0]
        norm=np.linalg.norm(gsum)
        vdir=gsum/norm if norm>1e-24 else np.zeros(d)
        progress=min(1.0,round_id/float(max(1,est-1)))
        theta=(1-progress)*(math.pi/2)
        gamma=-BETA*math.cos(theta)+math.sqrt(max(0.0,1-(BETA*math.sin(theta))**2))
        g=BETA*g_diffused+gamma*vdir
        x=x_post
        sigma=float(np.clip(sigma*np.exp(R2*(np.linalg.norm(g)-1)),SIGMA_MIN,sigma_max))
        round_id+=1
        if a.termination=="consensus_or_budget" and a.check_consensus(x,round_id):
            break
        # The trusted stop check returns only a boolean; global candidates
        # and disagreement remain inside the evaluator.
    a.finish(x)

if __name__=="__main__":
    run(Agent())
