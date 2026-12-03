from cdo_agent import Agent,log
a=Agent()
x=[0.0]*a.dimension
a.evaluate(x)
if a.node_id==0:
    try:
        b=bytearray(256*1024*1024)
        for i in range(0,len(b),4096): b[i]=1
    except MemoryError:
        log('MEMORY_LIMIT_REJECTED')
        raise
    log('UNEXPECTED_ALLOCATION_SUCCEEDED')
a.finish(x)
