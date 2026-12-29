/* Independent C proof of a caller-owned checkpoint. Not a production VC10 shim.
 * The actual AOT callers must be regenerated to use equivalent lifetime rules.
 * No host jump across C++ destructors or into a returned stack frame. */
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct checkpoint {
    jmp_buf env;
    struct checkpoint *parent;
    uintptr_t guest_key;
    uint32_t esp, ebp, ebx, esi, edi;
    int value, active;
} checkpoint;
static _Thread_local checkpoint *top;
static int checks;
#define CHECK(x) do { ++checks; if (!(x)) { fprintf(stderr,"check failed: %s\n",#x); abort(); } } while(0)
static void enter(checkpoint *p, uintptr_t key) {
    CHECK(!p->active && key);
    p->parent=top; p->guest_key=key; p->active=1; p->value=0; top=p;
}
static void leave(checkpoint *p) {
    CHECK(top==p && p->active);
    top=p->parent; p->active=0; p->parent=NULL;
}
static int transfer(uintptr_t key,int value) {
    checkpoint *p=top;
    while(p && p->guest_key!=key)p=p->parent;
    if(!p || !p->active)return 0;
    while(top!=p)leave(top);
    p->value=value?value:1;
    longjmp(p->env,1);
}
static checkpoint outer, inner;
static uint32_t marker;
static void nested(void) {
    enter(&inner,0x2000);
    if(setjmp(inner.env)==0) {
        CHECK(transfer(0x2000,7)==0);
        abort();
    } else {
        CHECK(inner.value==7 && top==&inner);
        marker=1;
        transfer(0x1000,0);
        abort();
    }
}
int main(void) {
    CHECK(transfer(0x1000,5)==0);
    enter(&outer,0x1000);
    outer.esp=0x1234;outer.ebp=0x5678;outer.ebx=1;outer.esi=2;outer.edi=3;
    if(setjmp(outer.env)==0) {
        nested();
        abort();
    } else {
        CHECK(outer.value==1 && marker==1);
        CHECK(top==&outer && !inner.active);
        CHECK(outer.esp==0x1234 && outer.ebp==0x5678 && outer.ebx==1 &&
              outer.esi==2 && outer.edi==3);
        CHECK(transfer(0x2000,9)==0);
        leave(&outer);
    }
    CHECK(top==NULL && transfer(0x1000,4)==0);
    enter(&outer,0x1000);
    if(setjmp(outer.env)==0) {
        transfer(0x1000,-9);
        abort();
    } else {
        CHECK(outer.value==-9);
        leave(&outer);
    }
    printf("SSSS_CALLER_CHECKPOINT_TESTS %d 0\n",checks);
    return 0;
}
