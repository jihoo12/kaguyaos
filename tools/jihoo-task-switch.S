.text
.globl kaguya_context_switch
.type kaguya_context_switch,@function
kaguya_context_switch:
    # Bridge SysV to the kernel's Microsoft x64 ABI and run the real switch.
    movq 8(%rsp), %rax
    subq $56, %rsp
    movq %r8, 32(%rsp)
    movq %r9, 40(%rsp)
    movq %rax, 48(%rsp)
    movq %rdx, %r8
    movq %rcx, %r9
    movq %rsi, %rdx
    movq %rdi, %rcx
    movq %rdi, (%rsp)
    fildq (%rsp)
    movq %rdi, %xmm0
    movq %rsi, %xmm15
    punpcklqdq %xmm15, %xmm0
    punpcklqdq %xmm0, %xmm15
    call kaguya_win64_switch
    fistpq (%rsp)
    cmpq %rdi, (%rsp)
    jne 1f
    movq %xmm0, %rax
    cmpq %rdi, %rax
    jne 1f
    movq %xmm15, %rax
    cmpq %rsi, %rax
    jne 1f
    psrldq $8, %xmm0
    psrldq $8, %xmm15
    movq %xmm0, %rax
    cmpq %rsi, %rax
    jne 1f
    movq %xmm15, %rax
    cmpq %rdi, %rax
    jne 1f
    addq $56, %rsp
    ret
1:
    ud2
.size kaguya_context_switch, .-kaguya_context_switch

#define kaguya_context_switch kaguya_win64_switch
#include "../src/jihoo/standalone/task.S"
.section .note.GNU-stack,"",@progbits
