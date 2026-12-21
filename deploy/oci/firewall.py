#!/usr/bin/env python3
"""Own chains only: never flush Docker, OCI, or administrator firewall rules.

Run as root. First apply creates all chains before attaching them. Repeated apply
keeps an already attached configuration; use remove/apply to replace its rules.
"""
import argparse
import pwd
import subprocess

IN_CHAIN = "RIDDLE-TAVERN-IN"
OUT_CHAIN = "RIDDLE-TAVERN-OUT"


def run(binary, *args, check=True):
    return subprocess.run([binary, "-w", "5", *args], check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def exists(binary, *args):
    return run(binary, *args, check=False).returncode == 0


def remove(binary, uid):
    for parent, chain, match in (("INPUT", IN_CHAIN, []),
                                 ("OUTPUT", OUT_CHAIN, ["-m", "owner", "--uid-owner", str(uid)])):
        while exists(binary, "-C", parent, *match, "-j", chain):
            run(binary, "-D", parent, *match, "-j", chain)
        if exists(binary, "-L", chain):
            run(binary, "-F", chain)
            run(binary, "-X", chain)


def prepare(binary, uid, ipv6):
    if exists(binary, "-C", "INPUT", "-j", IN_CHAIN):
        raise RuntimeError(f"{binary}: input chain already attached; remove before replacing")
    for chain in (IN_CHAIN, OUT_CHAIN):
        if not exists(binary, "-L", chain):
            run(binary, "-N", chain)
        run(binary, "-F", chain)

    def add(*args):
        run(binary, "-A", IN_CHAIN, *args)

    add("-i", "lo", "-j", "ACCEPT")
    add("-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT")
    add("-m", "conntrack", "--ctstate", "INVALID", "-j", "DROP")
    if ipv6:
        add("-p", "ipv6-icmp", "-j", "ACCEPT")
        add("-p", "udp", "--sport", "547", "--dport", "546", "-j", "ACCEPT")
    else:
        add("-p", "icmp", "-m", "limit", "--limit", "20/second", "--limit-burst", "40", "-j", "ACCEPT")
        add("-p", "udp", "--sport", "67", "--dport", "68", "-j", "ACCEPT")
    suffix = "6" if ipv6 else "4"
    new = ["-p", "tcp", "--syn", "-m", "conntrack", "--ctstate", "NEW"]
    add(*new, "--dport", "22", "-m", "hashlimit", "--hashlimit-upto", "20/minute",
        "--hashlimit-burst", "20", "--hashlimit-mode", "srcip", "--hashlimit-name", "rt-ssh" + suffix,
        "--hashlimit-htable-max", "4096", "-j", "ACCEPT")
    for limit, mask in ((32, 128 if ipv6 else 32), (192, 0)):
        add(*new, "--dport", "5040", "-m", "connlimit", "--connlimit-above", str(limit),
            "--connlimit-mask", str(mask), "-j", "REJECT", "--reject-with", "tcp-reset")
    add(*new, "--dport", "5040", "-m", "hashlimit", "--hashlimit-upto", "120/minute",
        "--hashlimit-burst", "60", "--hashlimit-mode", "srcip", "--hashlimit-name", "rt-bc" + suffix,
        "--hashlimit-htable-max", "4096", "-j", "ACCEPT")
    add("-j", "DROP")

    # BC replies and local AI are allowed. This account cannot initiate other
    # network traffic, including requests to the cloud metadata endpoint.
    run(binary, "-A", OUT_CHAIN, "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT")
    run(binary, "-A", OUT_CHAIN, "-o", "lo", "-p", "tcp", "--dport", "5040", "-j", "ACCEPT")
    run(binary, "-A", OUT_CHAIN, "-j", "DROP")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("apply", "remove", "status"))
    args = parser.parse_args()
    uid = pwd.getpwnam("riddle-tavern").pw_uid
    binaries = ("iptables", "ip6tables")
    if args.action == "remove":
        for binary in binaries:
            remove(binary, uid)
        return
    if args.action == "status":
        for binary in binaries:
            print(binary)
            for chain in (IN_CHAIN, OUT_CHAIN):
                print(run(binary, "-S", chain, check=False).stdout)
        return
    attached = [exists(binary, "-C", "INPUT", "-j", IN_CHAIN) for binary in binaries]
    if all(attached):
        if not all(exists(binary, "-C", "OUTPUT", "-m", "owner", "--uid-owner", str(uid), "-j", OUT_CHAIN)
                   for binary in binaries):
            raise RuntimeError("partial firewall installation; inspect before replacing")
        print("Firewall already attached")
        return
    if any(attached):
        raise RuntimeError("partial firewall installation; inspect before replacing")
    try:
        for binary in binaries:
            prepare(binary, uid, binary == "ip6tables")
        for binary in binaries:
            run(binary, "-I", "OUTPUT", "1", "-m", "owner", "--uid-owner", str(uid), "-j", OUT_CHAIN)
            run(binary, "-I", "INPUT", "1", "-j", IN_CHAIN)
    except BaseException:
        for binary in binaries:
            remove(binary, uid)
        raise
    print("Firewall attached: TCP 22 and 5040; existing forwarded traffic unchanged")


if __name__ == "__main__":
    main()
