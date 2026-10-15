#!/usr/bin/env python3
"""tunnel_client.py — JellyPlex relay-tunnel responder.

Replicates PMS's RelayController from the live-captured spec (state doc §0b r5):
  plex.tv pushes  <Message host="X" port="P" command="startRelay"/>  over the pubsub SSE
  -> refresh relay host key from https://downloads.plex.tv/relay/relay_v1.pub
     (known_hosts line format:  [<host>]:<port> ssh-rsa <b64>)
  -> spawn:  PLEXTOKEN=<server-token> ssh -p <P> -N -R 0:127.0.0.1:<localPort>
        -o StrictHostKeyChecking=yes -o UserKnownHostsFile=<relayHostKey>
        -o PreferredAuthentications=password -o PubkeyAuthentication=no
        -l <plex-username> -F /dev/null <host>
     (the server token IS the ssh password; user = plex username; -N no shell;
      -R remote-forward: relay front's side tunnels back to OUR local server port;
      client TLS then flows front->tunnel->local fake, which serves the plex.direct
      cert by SNI and honours X-Plex-Target-Host routing.)

Usage (standalone/manual):  tunnel_client.py <front-host> [front-port] 
  env: JELLYPLEX_SERVER_TOKEN (required) JELLYPLEX_PLEX_USER (required)
       JELLYPLEX_RELAY_TARGET_PORT (default 32400) JELLYPLEX_RELAY_KEYDIR (default ~/.jellyplex)
Library (pubsub_client.py hook): ensure_relay(host, port, token, user, target_port)
"""
import os, stat, subprocess, sys, threading, urllib.request

_LOCK = threading.Lock()
_PROCS = {}     # host -> Popen
_KEYLINE_CACHE = {}   # (host,port) -> known_hosts file path

def _keydir():
    d = os.environ.get("JELLYPLEX_RELAY_KEYDIR", os.path.expanduser("~/.jellyplex"))
    os.makedirs(d, exist_ok=True)
    return d

def relay_pub_key():
    """Fetch the pinned relay fleet ssh host key (mirrors PMS 'Relay: refreshed host key')."""
    with urllib.request.urlopen("https://downloads.plex.tv/relay/relay_v1.pub", timeout=15) as r:
        data = r.read().decode().strip()
    # file is a bare 'ssh-rsa AAAA... comment' line
    parts = data.split()
    assert parts[0].startswith("ssh-"), f"unexpected relay pub key format: {data[:40]}"
    return data

def known_hosts_for(host, port, pub):
    kh = os.path.join(_keydir(), f"relayHostKey-{host}.txt")
    want = f"[{host}]:{port} {pub}"
    try:
        cur = open(kh).read()
    except OSError:
        cur = ""
    if want not in cur:
        with open(kh, "w") as f:
            f.write("# https://downloads.plex.tv/relay/relay_v1.pub\n" + want + "\n")
        os.chmod(kh, stat.S_IRUSR | stat.S_IWUSR)
    return kh

def _askpass_script(token):
    ap = os.path.join(_keydir(), "askpass.sh")
    with open(ap, "w") as f:
        f.write(f"#!/bin/sh\nprintf '%s' '{token}'\n")
    os.chmod(ap, 0o700)
    return ap

def ensure_relay(host, port, token=None, user=None, target_port=None):
    """Start (or report already-running) the reverse tunnel for relay front host:port."""
    token = token or os.environ["JELLYPLEX_SERVER_TOKEN"]
    user = user or os.environ["JELLYPLEX_PLEX_USER"]
    target_port = target_port or os.environ.get("JELLYPLEX_RELAY_TARGET_PORT", "32400")
    with _LOCK:
        p = _PROCS.get(host)
        if p and p.poll() is None:
            print(f"[tunnel] {host} already up (pid {p.pid})", flush=True)
            return p
        pub = relay_pub_key()
        kh = known_hosts_for(host, port, pub)
        ap = _askpass_script(token)
        argv = ["/usr/bin/ssh", "-p", str(port), "-N",
                "-R", f"0:127.0.0.1:{target_port}",
                "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={kh}",
                "-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no",
                "-o", "NumberOfPasswordPrompts=1", "-o", "ServerAliveInterval=30",
                "-o", "ConnectTimeout=10",
                "-l", user, "-F", "/dev/null", host]
        env = dict(os.environ, SSH_ASKPASS=ap, SSH_ASKPASS_REQUIRE="force",
                   DISPLAY=env_display(), PLEXTOKEN=token)
        env.pop("SSH_AUTH_SOCK", None)
        p = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             text=True)
        _PROCS[host] = p
        print(f"[tunnel] dialed {' '.join(argv)}", flush=True)
        threading.Thread(target=_drain, args=(host, p), daemon=True).start()
        return p

def env_display():
    return os.environ.get("DISPLAY", "jellyplex:0")

def _drain(host, p):
    tail = []
    for line in p.stderr:
        tail.append(line.rstrip())
        if len(tail) > 20:
            tail.pop(0)
    rc = p.wait()
    print(f"[tunnel] {host} exited rc={rc}" + (" | " + " / ".join(tail[-4:]) if tail else ""), flush=True)

def status():
    with _LOCK:
        return {h: (p.pid if p.poll() is None else None) for h, p in _PROCS.items()}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(2)
    host = sys.argv[1]
    port = sys.argv[2] if len(sys.argv) > 2 else "443"
    p = ensure_relay(host, port)
    rc = p.wait()
    print(f"tunnel ended rc={rc}", flush=True)
    sys.exit(rc)
