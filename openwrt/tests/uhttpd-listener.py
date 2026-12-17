#!/usr/bin/env python3
"""Compile the actual patched listener functions and exercise counter recovery."""
from pathlib import Path
import subprocess
import sys
import tempfile


def function(source, name):
    start=source.index('static void '+name+'(')
    begin=source.index('{',start)
    level=1;end=begin+1
    while level:
        level += (source[end]=='{') - (source[end]=='}')
        end += 1
    return source[start:end]


source=Path(sys.argv[1]).read_text()
functions='\n'.join(function(source,name) for name in ('uh_block_listener','uh_poll_listeners'))
prefix='''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
struct uloop_timeout {int unused;};
struct uloop_fd {void (*cb)(struct uloop_fd *, unsigned int);};
struct listener {struct uloop_fd fd; bool blocked;};
static struct listener entries[2];
static int n_blocked, n_clients, adds, deletes, fill;
static struct {int max_connections;} conf;
#define ULOOP_READ 1
#define list_for_each_entry(l,h,m) for(l=entries;l<entries+2;l++)
static void uloop_fd_delete(struct uloop_fd *fd) {deletes++;}
static void uloop_fd_add(struct uloop_fd *fd,int events) {adds++;}
'''
suffix='''
static void accept_callback(struct uloop_fd *fd,unsigned int events) {
    if (fill) {n_clients=conf.max_connections;uh_block_listener((struct listener *)fd);}
}
int main(void) {
    conf.max_connections=32;
    for (int cycle=0;cycle<10000;cycle++) {
        n_clients=0;
        for(int i=0;i<2;i++) {entries[i].fd.cb=accept_callback;uh_block_listener(&entries[i]);uh_block_listener(&entries[i]);}
        assert(n_blocked==2);
        fill=1;uh_poll_listeners(NULL);
        assert(n_blocked==2);
        fill=0;n_clients=0;uh_poll_listeners(NULL);
        assert(n_blocked==0 && !entries[0].blocked && !entries[1].blocked);
    }
    assert(adds==20000 && deletes==20000);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    variants={'fixed':functions,'old':functions.replace('\tif (l->blocked)\n\t\treturn;\n\n','',1)}
    assert variants['fixed']!=variants['old']
    for name,body in variants.items():
        path=root/(name+'.c');path.write_text(prefix+body+suffix)
        subprocess.run(['cc','-std=c99','-o',str(root/name),str(path)],check=True)
        result=subprocess.run([str(root/name)],capture_output=True)
        assert (result.returncode==0)==(name=='fixed'), (name,result.stderr)
print('PASS actual listener functions: old counter fails; fixed passes 10,000 cycles / two listeners')
