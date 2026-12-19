from typing import Optional, Dict
import os, json, requests
from urllib.parse import urlsplit

from src.utils import network_domain
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER as logger
from concurrent.futures import ThreadPoolExecutor

from src.utils.network import internet_available
from src.routing import tunneled_http as routing_http
from src.routing.policy import hidden_mode, is_local_address, service_egress_via_tor
from src.utils.ergo_node_url import ergo_node_url_problem, is_valid_ergo_node_url

env_manager = ConfigManager()

#: Ergo mainnet's conventional P2P port. Not a setting: a node's own P2P address is
#: never reported by anything this node can ask directly (see ``_p2p_address``
#: below, fed from the ``/peers/connected`` crawl -- the only place it is genuinely
#: *observed*), so this is the last-resort guess ``pow_networks._p2p_uri_for`` makes
#: for a candidate nobody's crawl ever saw on the wire: ``ledgers.ergo.NODE_URL``,
#: ``service_networks.default_instances``, or a peer's own ``ResolveNetwork``
#: answer. 9030 is what the reference node ships with, and observation bears that
#: out without making it a rule -- of 58 peers on one live mainnet node, 53 were on
#: 9030 and five were not (9020, 9029, 9031, 1540). Those five are exactly why an
#: observed port always wins over this one, and why guessing wrong for them is an
#: accepted cost rather than something an operator is asked to tune away: nothing
#: here can tell which five nodes exist to bias the guess towards.
MAINNET_P2P_PORT = 9030

#: Ergo mainnet's conventional REST API port. Used the same way as
#: :data:`MAINNET_P2P_PORT`: a peer suggested over ``Gateway.ResolveNetwork``
#: (``pow_networks._peer_suggested_endpoints``) is only ever known by its **P2P**
#: address -- that is the only uri this node (or any other following the same
#: convention) ever emits for a ``pow:ergo`` candidate, to a peer or to a guest alike
#: (see :data:`MAINNET_P2P_PORT`'s own docstring). Verifying a PoW requirement needs
#: the REST API, which that suggestion never carries, so the same host is tried on
#: this default instead -- one more guess, no better founded than the P2P one, and
#: dropped by the same verification like any other candidate if it is wrong.
MAINNET_REST_PORT = 9053

#: How long the crawl waits for one peer. The ``/info`` read had no limit before; a peer
#: that holds the connection open must not hold the crawl with it.
CRAWL_TIMEOUT = 5


class CrawlSkipped(requests.RequestException):
    """A hidden node did not ask this peer: it could not do so without being seen."""


def _crawl_get_json(url: str):
    """One GET of the crawl, answered as JSON.

    The crawl asks nodes that strangers announce, so the destination is chosen by whoever
    runs them, and a direct request shows them the IP address of the node. A hidden node
    (``routing.HIDDEN``) therefore sends it through Tor, as the ``pow:`` checks do
    (``pow_networks._get_json``), or does not send it: never directly. An address of the
    operator's own networks stays direct, since an exit could not reach it and only the
    operator can see that traffic. Failures are ``requests.RequestException``, which is
    what the crawl already handles.
    """
    host = urlsplit(url).hostname or ""
    if not hidden_mode() or is_local_address(host):
        response = requests.get(url, timeout=CRAWL_TIMEOUT)
        response.raise_for_status()
        return response.json()
    if not service_egress_via_tor():
        raise CrawlSkipped(f"{url}: not asked, hidden mode without routing.tor.SERVICE_EGRESS")
    try:
        status, body = routing_http.get(url, timeout=CRAWL_TIMEOUT)
        if status != 200:
            raise CrawlSkipped(f"{url}: HTTP {status}")
        return json.loads(body)
    except CrawlSkipped:
        raise
    except Exception as e:  # a transport failure of the tunnel, or a body that is not JSON
        raise CrawlSkipped(f"{url} (through Tor): {type(e).__name__}") from e


def __available_ergo_node(url: Optional[str], crawl: bool = False) -> Optional[Dict]:
    ergo_node_url = env_manager.get("ledgers.ergo.NODE_URL") if not url else url
    problem = ergo_node_url_problem(ergo_node_url)
    if problem:
        logger(f"Cannot check the Ergo node: {problem}")
        return None
    try:
        info_url = f"{str(ergo_node_url).strip().rstrip('/')}/info"
        if crawl:
            data = _crawl_get_json(info_url)
        else:
            response = requests.get(info_url)
            response.raise_for_status()
            data = response.json()

        expected = network_domain.first_block_of(network_domain.POW_NAME_PREFIX + "ergo")
        if str(data.get("genesisBlockId") or "").lower() == expected:
            return {
                "isMining": data.get("isMining", False),
                "parameters": data.get("parameters", {}),
                "eip27Supported": data.get("eip27Supported", False),
                "appVersion": data.get("appVersion", "unknown")
            }
        else:
            logger(f"Ergo node {ergo_node_url} is not on the mainnet or has an incorrect genesis block ID. The genesisBlockId is {data.get('genesisBlockId')}, expected {expected}.")
            return None
    except requests.exceptions.RequestException as e:
        logger(f"Error connecting to Ergo node: {e}")
        return None

def _p2p_address(peer: Dict) -> Optional[str]:
    """``host:port`` of a ``/peers/connected`` entry's P2P endpoint, or None.

    Ergo serializes the field as Java's ``InetSocketAddress.toString()``, so what
    arrives is ``/1.2.3.4:9030`` when the peer was reached by address and
    ``name/1.2.3.4:9030`` when a name was resolved first. The part after the last
    ``/`` is the one that was actually connected to, which is the one worth keeping.

    This is the only place the P2P port is *observed* rather than assumed. A node's
    own ``/info`` does not carry its P2P address -- it reports ``restApiUrl`` and
    nothing else addressable -- so a peer learned from anywhere but this crawl has no
    observed port and gets the configured default instead (see
    ``src/manager/pow_networks.py``).
    """
    raw = peer.get("address")
    if not isinstance(raw, str):
        return None
    candidate = raw.rsplit("/", 1)[-1].strip()
    # Rightmost colon: an IPv6 literal is bracketed, so this is the port separator.
    host, separator, port = candidate.rpartition(":")
    if not separator or not host:
        return None
    try:
        if not 0 < int(port) < 65536:
            return None
    except ValueError:
        return None
    return candidate


def get_refresh_peers() -> Dict[str, Dict]:
    http_peers_file = env_manager.get("ledgers.ergo.HTTP_PEERS_PATH")
    if not os.path.exists(http_peers_file):
        os.makedirs(os.path.dirname(http_peers_file), exist_ok=True)
        with open(http_peers_file, 'w') as f:
            f.write("{}")
    
    with open(http_peers_file, 'r') as f:
        peers = json.load(f)
        
    current_node = env_manager.get("ledgers.ergo.NODE_URL")
    if is_valid_ergo_node_url(current_node) and current_node not in peers:
        peers[current_node] = {}
    
    available_peers = {}
    checked_peers = set(peers.keys())
    
    def fetch_peers(url: str):
        try:
            data = _crawl_get_json(f"{url}/peers/connected")
            
            for peer in data:
                rest_api_url = peer.get("restApiUrl")
                if rest_api_url and rest_api_url not in checked_peers:
                    checked_peers.add(rest_api_url)
                    
                    node_info = __available_ergo_node(rest_api_url, crawl=True)
                    if node_info:
                        # Added alongside the existing keys, never replacing the
                        # entry's shape: a file written by an older nodo simply has
                        # no p2pAddress, and every reader already tolerates that.
                        p2p_address = _p2p_address(peer)
                        if p2p_address:
                            node_info["p2pAddress"] = p2p_address
                        available_peers[rest_api_url] = node_info
                        logger(f"Found available Ergo node: {rest_api_url}")
                        fetch_peers(rest_api_url)
        except requests.RequestException as e:
            logger(f"Error fetching peers from {url}: {e}")
    
    with ThreadPoolExecutor(max_workers=10) as executor:
        executor.map(fetch_peers, peers.keys())
    
    # A crawl that reached nobody learned nothing, so it must not erase what the last
    # one found: those entries are the only seeds the next attempt has.
    if available_peers:
        with open(http_peers_file, 'w') as f:
            json.dump(available_peers, f)
        
    return available_peers
    
def check_ergo_node_availability():
    """
    Checks the availability of the current Ergo node. If the current node is not available,
    it attempts to find a new available node from refreshed peers and updates the environment
    variable "ledgers.ergo.NODE_URL" with the new node URL.
    - Retrieves the current Ergo node URL from the environment.
    - Checks if the current Ergo node is available.
    - If not available, logs the unavailability and fetches a list of refreshed available peers.
    - If no available peers are found, keeps the current value: an unreachable node
      may come back, while an empty one never does (it used to be cleared here, which
      left every later Ergo request aimed at the relative URL "/info" -- #441).
    - If available peers are found, updates the "ledgers.ergo.NODE_URL" environment variable with the
      first available peer and logs the update.
    Note: Check for equality in case it has been manually changed.
    """
    
    if not internet_available():
        return
    
    current_ergo_node = env_manager.get("ledgers.ergo.NODE_URL")
    if __available_ergo_node(current_ergo_node):
        return
    
    logger(f"Ergo node {current_ergo_node} is not available.")
    availables = get_refresh_peers()  # New refreshed available peers.
    
    if not availables:
        logger("No available Ergo nodes found; keeping ledgers.ergo.NODE_URL as it is.")
        return
    if current_ergo_node != env_manager.get("ledgers.ergo.NODE_URL"):
        return  # Changed by hand while we were crawling; that choice wins.
    
    new_ergo_node_url = next(iter(availables))
    env_manager.set("ledgers.ergo.NODE_URL", new_ergo_node_url)
    logger(f"ledgers.ergo.NODE_URL has been updated to {new_ergo_node_url}")
