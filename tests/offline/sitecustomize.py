"""No test reaches the internet: a host name other than this computer's is not looked up and an address other than its own
is not connected to, as on a machine without a network. tests/__init__.py loads this file into the test run and puts its
folder on PYTHONPATH, so every Python a test starts (`python -m ecadlib ...`) loads it too: Python imports sitecustomize
at its start. A test that sets PYTHONPATH for a child must keep what is there. ECADLIB_TESTS_NET=FILE writes each try down."""
import errno, os, socket, sys


def local(host):
    h = (host.decode("ascii", "replace") if isinstance(host, bytes) else str(host or "")).lower().strip("[]").split("%")[0].rstrip(".")
    return h in ("", "localhost", "::", "::1", "0.0.0.0") or h.endswith(".localhost") or h.startswith(("127.", "::ffff:127."))


def note(host):
    if os.environ.get("ECADLIB_TESTS_NET"):
        import traceback
        at = [f"{os.path.basename(f.filename)}:{f.lineno}" for f in traceback.extract_stack() if "site-packages" not in f.filename][:-2]
        with open(os.environ["ECADLIB_TESTS_NET"], "a", encoding="utf-8") as f:
            f.write(f"{host}\t{' '.join(sys.argv[:4])}\t{' < '.join(reversed(at[-8:]))}\n")
    return f"{host}: no test reaches the internet (tests/offline/sitecustomize.py)"


def install():
    look_up, connect, connect_ex, own_name = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex, socket.getfqdn

    def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        if not local(host):
            try:                                # an address written as a number is only read, nothing is asked
                return look_up(host, port, family, type, proto, flags | socket.AI_NUMERICHOST)
            except socket.gaierror:
                raise socket.gaierror(socket.EAI_NONAME, note(host)) from None
        return look_up(host, port, family, type, proto, flags)

    def refused(sock, address):
        return sock.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple) and not local(address[0])

    def guarded(self, address):
        if refused(self, address):
            raise OSError(errno.ENETUNREACH, note(address[0]))
        return connect(self, address)

    def guarded_ex(self, address):
        if refused(self, address):
            note(address[0])
            return errno.ENETUNREACH
        return connect_ex(self, address)
    # http.server asks for the name of the address it binds: 14.8 s for 127.0.0.1 on GitHub's Macs (ecadlib/localserver.py)
    socket.getfqdn = lambda name="": name if name and local(name) else own_name(name)
    socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex = getaddrinfo, guarded, guarded_ex
    socket.ecadlib_tests_offline = True


if not getattr(socket, "ecadlib_tests_offline", False):
    install()
