"""How this node reaches a peer: the routing backends.

The root of the tree of layers of a peer address is its transport (``Uri.protocol``), and
the formal of that root says the network that reaches it. ``tcp`` is the clearnet; ``tor-onion-v3`` is a Tor v3
onion service. Each network is a :class:`~src.routing.base.RoutingBackend`, and
:mod:`src.routing.registry` picks the backend for an address.

See docs/proposals/onion-routing-tor-backend.md.
"""
