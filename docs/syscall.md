# System Calls

These are the native KEF calls. [Linux ELF processes](linux.md) use a separate syscall table. Both use the AMD64 `syscall`/`sysret` interface. Pass the number in `RAX` and arguments in `RDI`, `RSI`, `RDX`, `R10`, `R8` and `R9`. The result replaces `RAX`. The entry code preserves argument registers. `RCX` and `R11` are clobbered. Unknown native calls return `0xffffffffffffffff`.

Every process has its own address space. Buffers must be user-accessible on every page in the caller's address space. Outputs must also be writable. Kernel identity mappings are inaccessible to userspace.

---

## I/O

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 0 | `print` | `RDI=ptr, RSI=len` | — | Write UTF-8 string to console |
| 6 | `xhci_poll` | — | — | Poll xHCI for USB events. Not needed with `read` on the console, which polls on the caller's behalf |
| 8 | `read_key` | — | `u8` | Read one key from keyboard buffer (0 if empty, never blocks). Prefer `read` on fd 0 |
| 9 | `clear` | — | — | Clear the screen |

## Memory

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 28 | `heap_grow` | `RDI=bytes` | `old_end` | Map `bytes` (rounded up to pages) of zeroed memory at the end of the process heap (`0x7000_0000_0000`, up to 256 MiB). Returns the previous end, or 0 on failure. `heap_grow(0)` returns the current end. |
| 1, 2, 10 | *(retired)* | — | `0` | Former kernel-side `alloc`/`free`/`realloc`. Applications can manage allocations in userspace with `heap_grow`. |

## Tasks

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 3 | `add_task` | `RDI=entry, RSI=user_rsp` | `task_id` | Spawn a user-mode thread sharing the caller's address space |
| 4 | `yield` | — | — | Yield (cooperative context switch) |
| 5 | `terminate` | `RDI=exit_code` | — | Terminate current task |
| 16 | `get_task_status` | `RDI=task_id` | `u64` | Query task state (0 ready, 1 running, 2 terminated, 3 sleeping or unknown, 4 waiting) |
| 17 | `get_task_exit_code` | `RDI=task_id` | `u64` | Get terminated task's exit code |
| 21 | `exec` | `RDI=name_ptr, RSI=name_len` | `task_id` | Start a KEF or supported Linux ELF with no arguments and fresh console descriptors |
| 22 | `exec2` | `RDI=name_ptr, RSI=name_len, RDX=args_ptr, R10=args_len` | `task_id` | As above with up to 2 KiB of argument text. Legacy text splits at whitespace for ELF programs |
| 25 | `sleep` | `RDI=milliseconds` | `0` | Sleep in scheduler ticks, or yield for zero milliseconds |
| 26 | `wait_task` | `RDI=task_id` | `exit_code` | Block current task until the target task exits |

Wait results become eligible for recycling after 128 more tasks are reaped. Pending waiters keep their result. Waiting for a missing task or for oneself returns all ones.

## File descriptors

Each process has up to 32 descriptors. fds 0, 1 and 2 start as the console; `exec`/`exec2` give the child a fresh table, `spawn` copies three chosen descriptors into the child's fds 0–2, and `add_task` threads share their creator's table. A process's descriptors are closed as soon as it terminates. `print` in `user/jihoo/kaguya.jh` writes to fd 1, so program output follows redirection. Errors are negative codes: `-2` invalid argument, `-5` disk or 4 GiB size limit reached, `-6` file not found (including a descriptor whose file was deleted or replaced), `-7` bad descriptor or wrong access mode, `-8` table full, `-9` broken pipe, `-10` address in use, `-11` timed out, `-12` network unreachable (no NIC, no address, or ARP failed), `-13` not connected/bound, `-14` connection refused, `-15` connection reset.

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 29 | `open` | `RDI=name_ptr, RSI=name_len, RDX=flags` | `fd` | Open a file. Flags: `READ=1`, `WRITE=2`, `CREATE=4`, `TRUNC=8`, `APPEND=16`; at least one of READ/WRITE, and CREATE/TRUNC/APPEND need WRITE |
| 30 | `read` | `RDI=fd, RSI=buf_ptr, RDX=len` | `bytes` | Read from the current offset; 0 at end of file. On the console it sleeps until at least one key arrives (the console has no end of input); while a reader waits, the BSP timer tick polls xHCI, or the idle loop in the hardware shell |
| 31 | `write` | `RDI=fd, RSI=buf_ptr, RDX=len` | `bytes` | Write at the current offset (end of file with APPEND); goes straight to disk. Writing past the end zero-fills the gap. Short only when the disk fills up |
| 32 | `close` | `RDI=fd` | `0` | Release a descriptor |
| 33 | `seek` | `RDI=fd, RSI=offset (signed), RDX=whence` | `offset` | Set the offset relative to `0`=start, `1`=current, `2`=end. Only valid on files |
| 34 | `pipe` | `RDI=fds_ptr` (`[usize; 2]`, 8-byte aligned) | `0` | Create a 4 KiB pipe; stores the read end, then the write end. Reads block while it is empty and return 0 once every write end is closed; writes block while it is full and return `-9` once every read end is closed |
| 35 | `spawn` | `RDI=name_ptr, RSI=name_len, RDX=args_ptr, R10=args_len, R8=stdio_ptr` (`[usize; 3]`, 8-byte aligned) | `task_id` | Like `exec2`, but the child's fds 0, 1 and 2 copy the caller's descriptors listed at `stdio_ptr`. Returns `0xffffffffffffffff` on failure. A copied file keeps its own offset |
| 36 | `fd_kind` | `RDI=fd` | `kind` | `0` console, `1` file, `2` pipe, `3` socket, or `-7` if unused |
| 43 | `spawnv` | Same as `spawn` | `task_id` or negative error | Start a KEF or supported ELF with up to 2 KiB of NUL-terminated arguments, excluding the program name. Zero bytes means no arguments. ELF preserves each argument, including empty strings. KEF v1 joins them with spaces |

## Filesystem (KAGFAT16)

Use UTF-8 paths of up to 255 bytes, including separators. File components have a 21-byte limit and directory names have a 27-byte limit. Relative paths start at the working directory. Leading `/` starts at the root. Repeated separators, `.` and `..` are supported. Children inherit the working directory. Native threads share it through the file table.

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 11 | `fs_format` | — | `i32` | Format legacy KAGFAT16. The USB workspace and large NVMe volumes refuse this operation with `-2` |
| 12 | `fs_ls` | `RDI=buf_ptr, RSI=max_entries` | `count` | List the root directory |
| 13 | `fs_write` | `RDI=name_ptr, RSI=name_len, RDX=data_ptr, R10=data_len` | `i32` | Create or replace a file with nonempty data |
| 14 | `fs_read` | `RDI=name_ptr, RSI=name_len, RDX=buf_ptr, R10=buf_len` | `bytes_read` | Read from offset zero. A null pointer or zero buffer length queries the size |
| 15 | `fs_rm` | `RDI=name_ptr, RSI=name_len` | `i32` | Delete a file |
| 45 | `replace` | Same as `fs_write` | `0` or error | Stage a replacement including an empty file and flush USB or NVMe storage |
| 46 | `list_dir` | `RDI=path_ptr, RSI=path_len, RDX=buf_ptr, R10=max_entries` | `count` | List the requested directory |
| 47 | `mkdir` | `RDI=path_ptr, RSI=path_len` | `0` or error | Create one directory |
| 48 | `rmdir` | `RDI=path_ptr, RSI=path_len` | `0` or error | Remove an empty directory |
| 49 | `chdir` | `RDI=path_ptr, RSI=path_len` | `0` or error | Set the current working directory |
| 50 | `getcwd` | `RDI=buf_ptr, RSI=capacity` | `bytes` or error | Copy the absolute path without a trailing NUL. Returns `-2` if the buffer is too small |
| 52 | `fs_sync` | — | `0`, `1` or `-3` | Flush the USB or NVMe write cache. Returns `0` on success, `1` for a temporary RAM disk and `-3` on failure |
| 53 | `fs_usage` | — | Packed `u64` or `-3` | Count allocatable clusters and global directory slots. Returns `-3` if the metadata cannot be read |
| 55 | `rename` | `RDI=from_ptr, RSI=from_len, RDX=to_ptr, R10=to_len` | `0` or error | Move a path in the mounted filesystem. Both paths resolve against the working directory. An existing target file is replaced. Open descriptors to the source follow the move |

The shell uses `sync` and `df` for calls 52 and 53. The low 16 bits of `fs_usage` give the total number of 4 KiB data clusters. Bits 16–31 give the free cluster count, bits 32–47 give the free slots across all directories, and bits 48–63 identify the storage medium (1 for RAM, 2 for NVMe, 3 for USB). NVMe volumes with 65,278 clusters have 1,024 slots. All other supported layouts have 256 slots. RAM files still disappear on reboot. Use `shutdown` before unplugging the USB drive.

Calls 12 and 46 return the total entry count and copy up to the requested capacity. Each 8-byte-aligned record occupies 64 bytes. The name starts at offset 0, its length at 47, the 64-bit size at 48 and the 16-bit first cluster at 56. Directories use `0xffff` for the first cluster.

Additional errors include `-3` I/O failure, `-16` unsupported executable, `-17` image too large or allocation failure, `-18` already exists, `-19` is a directory, `-20` expected a directory, `-21` directory not empty, `-22` path too long and `-23` directory busy.

## Terminal

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 19 | `write_cell` | `RDI=row, RSI=col, RDX=char, R10=fg, R8=bg` | — | Write a single terminal cell |
| 20 | `write_region` | `RDI=row, RSI=col, RDX=ptr, R10=len, R8=width` | — | Write a batch of terminal cells |
| 44 | `terminal_size` | — | `u64` | Rows in the high 32 bits, columns in the low 32 bits |
| 51 | `scrollback` | `RDI=action` | offset in rows | 0 returns to live output, 1 pages up and 2 pages down. New text restores the live screen. Invalid actions return `-2` |

## Network

Sockets are descriptors. IPv4 addresses are packed as for `net_send_ping` (`a.b.c.d` → `a | b<<8 | c<<16 | d<<24`); ports are host byte order. A UDP socket is bound on first use if `bind` was not called (ephemeral ports start at 50000; 49152 belongs to the kernel DNS client). A connected UDP socket accepts datagrams only from its peer and supports `read`/`write`, so it works with pipes and redirection. Each socket queues at most 16 datagrams; more are dropped. Payloads are limited to 1472 bytes (no IP fragmentation).

A TCP socket is a client stream: `connect` blocks until the handshake completes, `read` blocks until data arrives and returns 0 after the peer closes, and `write` blocks until everything is queued (8 KiB send buffer, 16 KiB receive window). Closing the last descriptor sends a FIN after queued data; the kernel keeps the connection until it is acknowledged. Lost segments are retransmitted with a doubling timeout starting at 1 s; after 6 retries the connection fails with `-11`. Out-of-order segments are dropped and re-acknowledged. There are no listening TCP sockets yet, `bind`/`sendto`/`recvfrom` reject TCP sockets, and `read` has no timeout.

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 37 | `socket` | `RDI=kind` | `fd` | `1` = UDP, `2` = TCP |
| 38 | `bind` | `RDI=fd, RSI=port` | `port` | Bind a local port; `0` picks an ephemeral one. Returns the bound port |
| 39 | `connect` | `RDI=fd, RSI=ip_packed, RDX=port` | `0` | UDP: set the default peer and filter incoming datagrams to it. TCP: open the connection (blocks; `-14` if refused, `-11` if unanswered) |
| 40 | `sendto` | `RDI=fd, RSI=buf_ptr, RDX=len, R10=ip_packed, R8=port` | `bytes` | Send one datagram; ip and port both `0` mean the connected peer |
| 41 | `recvfrom` | `RDI=fd, RSI=buf_ptr, RDX=len, R10=addr_ptr, R8=timeout_ms` | `bytes` | Block for one datagram, truncated to `len`. `addr_ptr` (optional, 4-byte aligned) receives `{ ip: [u8; 4], port: u16, _reserved: u16 }`. `timeout_ms` of `0` waits forever, otherwise `-11` on timeout |
| 23 | `net_send_ping` | `RDI=dst_ip_packed` | `seq` | Send ICMP Echo Request (returns sequence number, 0 on failure) |
| 24 | `net_recv_ping` | `RDI=buf_ptr, RSI=buf_len` | `bytes` | Receive ICMP Echo Reply (non-blocking, returns bytes copied) |
| 27 | `resolve` | `RDI=name_ptr, RSI=name_len` | packed IPv4 | Resolve a DNS A record, or return zero on failure |

## System

| # | Name | Arguments | Return | Description |
|---|------|-----------|--------|-------------|
| 7 | `shutdown` | — | — | Power off the machine |
| 54 | `reboot` | — | `-2` or `-3` on failure | Flush the large NVMe development disk and request a cold UEFI reset. Other media return `-2`. A failed preflight flush returns `-3` before device shutdown |
| 18 | `run_ap_scheduler` | — | `-2` on polled boots | Enter the AP scheduler loop. The diskless hardware shell and USB workspace reject this call because they run without external interrupts. |
| 42 | `active_provider` | `RDI=service, RSI=buffer, RDX=capacity` | byte count | Copy the current provider name without a trailing NUL. Service 0 is the network (`none` if offline), 1 is the display (including GOP fallback). Return `-2` for an unknown service, invalid user buffer or insufficient capacity. |

---

## Notes

- **String args**: Pass a pointer and length (e.g., `RDI=name_ptr, RSI=name_len`).
- **Packed IP**: For `net_send_ping`, pack 4 bytes of IPv4 into a single `u32` (e.g., `0x0202000A` for `10.0.2.2`).
- **Task IDs**: Returned by `add_task`, `exec`, `exec2`. Use with `wait_task`, `get_task_status`, or `get_task_exit_code`.
- **ICMP replies**: `net_recv_ping` is non-blocking. Call `yield` in a loop to poll for replies.
