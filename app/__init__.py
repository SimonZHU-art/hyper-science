"""Hyper Science research prototype."""
import os
# Local research materials do not opt in to hosted workflow tracing merely
# because a different application set these environment flags on the machine.
os.environ['LANGSMITH_TRACING']='false'
os.environ['LANGCHAIN_TRACING_V2']='false'
VERSION = '0.5.4-prototype'
