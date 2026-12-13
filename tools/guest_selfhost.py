"""Rebuild Jihoo and native programs through the guest shell and check persistence."""
import re


NATIVE = ('ls', 'cat', 'write', 'rm', 'edit', 'ping', 'wget', 'init', 'rebuild')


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
    return proof_of_comparison(output)


def proof_of_comparison(output):
    match = re.search(r'\nIdentical files \(([1-9]\d*) bytes\)\nSHA-256 ([0-9a-f]{64})\n', output)
    if not match:
        raise RuntimeError(f'Missing compiler comparison\n{output}')
    return int(match[1]), match[2]


def native_programs(command):
    print('Building native programs with the guest-built compiler', flush=True)
    output = command('rebuild user ./jihoo3', timeout=600)
    if ('Build complete in /build' not in output or 'Task terminated with exit code 0' not in output or
            re.findall(r'\[elf\] exit (\d+)', output) != ['0'] * len(NATIVE)):
        raise RuntimeError(f'Guest failed to build its native programs. Prepare a fresh selfhost image.\n{output}')
    check_native(command)


def check_native(command):
    listing = command('/build/ls.kef -1 /build')
    if any(f'{name}.kef' not in listing.splitlines() for name in NATIVE):
        raise RuntimeError(f'Rebuilt ls did not find all the KEFs\n{listing}')
    # USB ships the offline set. Its new ping and wget stay in /build.
    installed = command('ls -1 /').splitlines()
    for name in NATIVE:
        if name in ('ping', 'wget') and f'{name}.kef' not in installed:
            continue
        if 'Identical files' not in program(command, f'./compare /{name}.kef /build/{name}.kef'):
            raise RuntimeError(f'Rebuilt {name} differs from the installed version')
    shell = command('/build/init.kef')
    if 'Nested shell.' not in shell or '[kef] loaded ' not in shell:
        raise RuntimeError(f'Could not start the rebuilt shell\n{shell}')
    if 'Task terminated with exit code 0' not in command('exit'):
        raise RuntimeError('Could not return to the original shell')


def build_system(command):
    print('Building Jihoo twice, kas, native programs and the edited kernel inside kaguyaOS', flush=True)
    result = command('rebuild all', timeout=2400)
    if ('Build complete in /build' not in result or 'Task terminated with exit code 0' not in result or
            'Assembling /user/runtime.S' not in result or 'Linking /build/os.efi' not in result or
            any(code != '0' for code in re.findall(r'\[elf\] exit (\d+)', result))):
        raise RuntimeError(f'Full system build failed\n{result}')
    size, digest = proof_of_comparison(result)
    print(f'Guest compilers matched ({size} bytes), SHA-256 {digest}. Rebooting...', flush=True)
    return size, digest


def after_system_boot(command, proof):
    command('cd /build')
    if compare(command) != proof:
        raise RuntimeError('The guest-built compilers changed after reboot')
    check_native(command)
    command('cd /')
    if 'refusing to overwrite input or program' not in command('ls > /build/ls.kef'):
        raise RuntimeError('Shell did not resolve ls to the guest build')
    if 'refusing to overwrite input or program' not in command('jihoo > /build/jihoo3'):
        raise RuntimeError('Shell did not resolve jihoo to the guest build')
    print('Repeating the entire build from the guest kernel, shell and compiler', flush=True)
    command('cd /build')
    if 'Task terminated with exit code 0' not in command('cat os.efi > first.efi', timeout=60):
        raise RuntimeError('Could not save the booted kernel for comparison')
    result = command('rebuild all ./jihoo3', timeout=2400)
    if ('Build complete in /build' not in result or 'Task terminated with exit code 0' not in result or
            proof_of_comparison(result) != proof):
        raise RuntimeError(f'The rebuilt system could not reproduce its compiler and kernel\n{result}')
    kernel = proof_of_comparison(program(command, './compare first.efi os.efi'))
    # Only the disposable overlay is modified. Keep --command usable afterward.
    source = '/src/standalone/system_shell.jh'
    if 'Task terminated with exit code 0' not in command(f'cat {source} > entry.jh'):
        raise RuntimeError('Could not preserve the kernel entry source')
    if 'Wrote 6 bytes' not in command(f'write {source} broken'):
        raise RuntimeError('Could not stage a compiler error')
    failed = command('rebuild kernel ./jihoo3', timeout=1200)
    if 'Linking /build/os.efi' not in failed or 'build stopped' not in failed or 'Build complete' in failed:
        raise RuntimeError(f'Broken kernel build did not stop at the compiler\n{failed}')
    if proof_of_comparison(program(command, './compare first.efi os.efi')) != kernel:
        raise RuntimeError('A failed kernel build replaced the last good image')
    if 'Task terminated with exit code 0' not in command(f'cat entry.jh > {source}'):
        raise RuntimeError('Could not restore the kernel entry source')
    command('rm entry.jh')
    command('rm first.efi')
    command('cd /')
    print(f'Identical guest kernels ({kernel[0]} bytes), SHA-256 {kernel[1]}. Failed build preserved EFI.', flush=True)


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
    native_programs(command)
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
    if 'export fn kaguya_main' not in command('/build/cat.kef /lib/native.jh'):
        raise RuntimeError('Rebuilt native file viewer failed after reboot')
    command('cd /')
    print('Rebuilt compiler, native KEFs, comparison and greeting passed after reboot', flush=True)
