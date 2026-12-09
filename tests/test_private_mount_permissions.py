#!/usr/bin/env python3
"""Regression for owner-only organizer umask and non-root node bind mounts."""
import asyncio
import os
import stat
import sys
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from rpc_competition import stage_submission,private_endpoint,failure_code

def mode(path):
    return stat.S_IMODE(path.stat().st_mode)

async def verify():
    previous=os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix='cdo-permission-test-') as tmp:
            root=Path(tmp)
            source=root/'source'; nested=source/'pkg'/'sub'
            nested.mkdir(parents=True)
            (nested/'agent.py').write_text('pass')
            stage=root/'stage'
            stage_submission(source,stage)
            assert mode(root)==0o700 and mode(source)==0o700
            assert all(mode(p)==0o755 for p in (stage,stage/'pkg',stage/'pkg'/'sub'))
            assert mode(stage/'pkg'/'sub'/'agent.py')==0o644
            sockroot=root/'sockets';sockroot.mkdir(mode=0o700)
            path,server,connected=await private_endpoint(sockroot,0)
            try:
                assert mode(sockroot)==0o700 and mode(path)==0o755
                assert mode(path/'agent.sock')==0o666
            finally:
                server.close();await server.wait_closed();connected.cancel()
            assert failure_code('Agent 0 exited before connecting')=='agent_startup'
            assert failure_code('FE overrun cap exceeded')=='fe_cap'
            assert failure_code('some private detail')=='evaluation_error'
    finally:
        os.umask(previous)

if __name__=='__main__':
    asyncio.run(verify())
    print('PRIVATE_UMASK_MOUNT_PASS')
