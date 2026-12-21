#!/usr/bin/env python3
"""Add only HTTPS/HTTP and a four-port BC pool before the existing host guard."""
import argparse
import pwd
import subprocess

IN_CHAIN = 'RIDDLE-WEB-IN'
OUT_CHAIN = 'RIDDLE-WEB-OUT'


def run(binary, *args, check=True):
    return subprocess.run([binary, '-w', '5', *args], capture_output=True, text=True, check=check)


def exists(binary, *args):
    return run(binary, *args, check=False).returncode == 0


def remove(binary, uid):
    for parent, chain, match in (('INPUT', IN_CHAIN, []),
                                 ('OUTPUT', OUT_CHAIN, ['-m', 'owner', '--uid-owner', str(uid)])):
        while exists(binary, '-C', parent, *match, '-j', chain):
            run(binary, '-D', parent, *match, '-j', chain)
        if exists(binary, '-L', chain):
            run(binary, '-F', chain)
            run(binary, '-X', chain)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('apply', 'remove', 'status'))
    args = parser.parse_args()
    uid = pwd.getpwnam('riddle-web').pw_uid
    binaries = ('iptables', 'ip6tables')
    if args.action == 'remove':
        for binary in binaries:
            remove(binary, uid)
        return
    if args.action == 'status':
        for binary in binaries:
            for chain in (IN_CHAIN, OUT_CHAIN):
                print(binary, run(binary, '-S', chain, check=False).stdout)
        return
    attached = [exists(binary, '-C', 'INPUT', '-j', IN_CHAIN) for binary in binaries]
    if all(attached):
        if not all(exists(binary, '-C', 'OUTPUT', '-m', 'owner', '--uid-owner', str(uid), '-j', OUT_CHAIN)
                   for binary in binaries):
            raise RuntimeError('Partial web firewall installation')
        return
    if any(attached):
        raise RuntimeError('Partial web firewall installation')
    try:
        for binary in binaries:
            if not exists(binary, '-C', 'INPUT', '-j', 'RIDDLE-TAVERN-IN'):
                raise RuntimeError('The base deny-by-default host firewall must be installed first')
            for chain in (IN_CHAIN, OUT_CHAIN):
                if not exists(binary, '-L', chain):
                    run(binary, '-N', chain)
                run(binary, '-F', chain)
            def add(*rule):
                run(binary, '-A', IN_CHAIN, *rule)
            add('-i', 'lo', '-j', 'RETURN')
            add('-m', 'conntrack', '--ctstate', 'ESTABLISHED,RELATED', '-j', 'RETURN')
            new = ['-p', 'tcp', '--syn', '-m', 'conntrack', '--ctstate', 'NEW']
            suffix = '6' if binary == 'ip6tables' else '4'
            add(*new, '-m', 'multiport', '--dports', '80,443', '-m', 'hashlimit',
                '--hashlimit-upto', '30/second', '--hashlimit-burst', '100',
                '--hashlimit-mode', 'srcip', '--hashlimit-name', 'rt-http' + suffix,
                '--hashlimit-htable-max', '4096', '-j', 'ACCEPT')
            for limit, mask in ((32, 128 if binary == 'ip6tables' else 32), (192, 0)):
                add(*new, '--dport', '15040:15043', '-m', 'connlimit', '--connlimit-above', str(limit),
                    '--connlimit-mask', str(mask), '-j', 'REJECT', '--reject-with', 'tcp-reset')
            add(*new, '--dport', '15040:15043', '-m', 'hashlimit', '--hashlimit-upto', '120/minute',
                '--hashlimit-burst', '60', '--hashlimit-mode', 'srcip', '--hashlimit-name', 'rt-pool' + suffix,
                '--hashlimit-htable-max', '4096', '-j', 'ACCEPT')
            add('-j', 'RETURN')
            run(binary, '-A', OUT_CHAIN, '-m', 'conntrack', '--ctstate', 'ESTABLISHED,RELATED', '-j', 'ACCEPT')
            run(binary, '-A', OUT_CHAIN, '-o', 'lo', '-p', 'tcp', '-m', 'multiport',
                '--dports', '5040,8091,15040:15043', '-j', 'ACCEPT')
            run(binary, '-A', OUT_CHAIN, '-j', 'DROP')
        for binary in binaries:
            run(binary, '-I', 'OUTPUT', '1', '-m', 'owner', '--uid-owner', str(uid), '-j', OUT_CHAIN)
            run(binary, '-I', 'INPUT', '1', '-j', IN_CHAIN)
    except BaseException:
        for binary in binaries:
            remove(binary, uid)
        raise
    print('Web firewall attached; original host/Docker rules retained')


if __name__ == '__main__':
    main()
