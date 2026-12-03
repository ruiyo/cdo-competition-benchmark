#!/usr/bin/env python3
"""Participant utility: produce the outer Codabench ZIP from a submission directory."""
import argparse
from pathlib import Path
from build_bundle import make_submission
def main():
    p=argparse.ArgumentParser()
    p.add_argument('submission',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    if a.output.resolve().is_relative_to(a.submission.resolve()):
        raise ValueError('Output must be outside the submission directory')
    a.output.write_bytes(make_submission(a.submission))
    print(a.output)
if __name__=='__main__':main()
