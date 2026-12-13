"""Build the Jihoo compiler twice through the guest shell, then check the saved files."""
import re


def program(command, line, *, status=0, timeout=120):
    output = command(line, timeout=timeout)
    if output.count('[elf] loaded ') != 1 or re.findall(r'\[elf\] exit (\d+)', output) != [str(status)]:
        raise RuntimeError(f'Guest command failed: {line}\n{output}')
    return output


def enter(command):
    command('cd /qa-selfhost')
    if '\n/qa-selfhost\n' not in command('pwd'):
        raise RuntimeError('Could not enter /qa-selfhost')


def compare(command):
    output = program(command, './compare jihoo2 jihoo3')
    match = re.search(r'\nIdentical files \(([1-9]\d*) bytes\)\nSHA-256 ([0-9a-f]{64})\n', output)
    if not match:
        raise RuntimeError(f'Missing compiler comparison\n{output}')
    return int(match[1]), match[2]


def build(command):
    command('mkdir /qa-selfhost')
    if '\n0\n' not in command('status'):
        raise RuntimeError('Expected an unused /qa-selfhost directory')
    enter(command)
    flags = 'build --no-cache --freestanding --release /compiler/main.jh -o'
    for compiler, output in [('jihoo', 'jihoo2'), ('./jihoo2', 'jihoo3')]:
        print(f'Building {output} inside kaguyaOS with {compiler}', flush=True)
        program(command, f'{compiler} {flags} {output}', timeout=1200)
    program(command, './jihoo3 build --freestanding /lib/compare.jh -o compare')
    proof = compare(command)
    program(command, './jihoo3 build --freestanding /lib/hello.jh -o hello')
    if 'Files differ' not in program(command, './compare jihoo2 hello', status=1):
        raise RuntimeError('Guest comparison accepted different files')
    if '\nHello, kaguyaOS!\n' not in program(command, './hello kaguyaOS'):
        raise RuntimeError('The rebuilt compiler produced an invalid greeting')
    if 'Storage synchronized.' not in command('sync'):
        raise RuntimeError('Could not flush the guest-built compilers')
    print(f'Identical guest compilers ({proof[0]} bytes), SHA-256 {proof[1]}', flush=True)
    return proof


def after_reboot(command, proof):
    enter(command)
    if compare(command) != proof:
        raise RuntimeError('The guest-built compilers changed after reboot')
    if '\njihoo ' not in program(command, './jihoo3 --version'):
        raise RuntimeError('Could not start the saved compiler')
    if '\nHello, again!\n' not in program(command, './hello again'):
        raise RuntimeError('The compiled greeting did not survive reboot')
    command('cd /')
    print('Rebuilt compiler, byte comparison and greeting passed after reboot', flush=True)
