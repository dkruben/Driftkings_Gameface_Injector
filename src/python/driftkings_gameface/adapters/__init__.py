# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: 563604fe06e04dcca94ea61e217767d4394529fcf6d46d7864103a66c2b73ee2
"""Native adapters of DGI.

Everything that touches World of Tanks lives in this package and imports the
client modules lazily (inside functions), so importing ``driftkings_gameface``
or this package never requires or calls the game. Each adapter takes a
``natives`` object, which makes it testable with simulated natives; simulated
tests are NOT client validation.
"""
pass
