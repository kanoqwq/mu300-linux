/* Run the production page-pool allocator across devres failure/teardown. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t u32;
#define PAGE_SIZE 4096
#define GFP_KERNEL 0
#define DMA_BIDIRECTIONAL 0
#define dev_err(...) ((void)0)
struct page { unsigned char bytes[PAGE_SIZE << 2]; };
struct list_head { struct list_head *next; };
struct sipa_recv_mem_list {
    struct list_head list;
    void *virt;
    struct page *page;
    uintptr_t dma_addr;
    size_t size;
};
struct sipa_skb_array { struct list_head mem_list; };
struct sipa_skb_receiver { void *dev; struct sipa_skb_array *fill_array[1]; };
static struct page pool;
static struct sipa_recv_mem_list record;
static int fault, pages, tracked, record_live, maps, added, at_head;
static struct page *dev_alloc_pages(u32 order) {
    assert(order<=2); if(fault==1)return NULL; assert(!pages);pages++;return &pool;
}
static void __free_pages(struct page *p,u32 order) {
    assert(p==&pool && order<=2 && pages==1);pages--;
}
static void *devm_kzalloc(void *dev,size_t n,int flags) {
    (void)dev;(void)flags;assert(n==sizeof(record));if(fault==2)return NULL;
    assert(!tracked && !record_live);tracked=record_live=1;memset(&record,0,n);return &record;
}
static void __attribute__((unused)) kfree(void *p) {
    assert(p==&record && record_live);record_live=0;
}
static void devm_kfree(void *dev,void *p) {
    (void)dev;assert(p==&record && tracked && record_live);tracked=record_live=0;
}
static void *page_to_virt(struct page *p) { assert(p==&pool);return p->bytes; }
static uintptr_t dma_map_single(void *dev,void *virt,size_t size,int direction) {
    (void)dev;assert(virt==pool.bytes && size>=PAGE_SIZE && direction==DMA_BIDIRECTIONAL);
    maps++;return fault==3?0:0x8000;
}
static bool dma_mapping_error(void *dev,uintptr_t addr) { (void)dev;return !addr; }
static void list_add(struct list_head *item,struct list_head *list) {
    assert(item==&record.list);list->next=item;added++;at_head=1;
}
static void list_add_tail(struct list_head *item,struct list_head *list) {
    list_add(item,list);at_head=0;
}
/* PRODUCTION_FUNCTION */
int main(void) {
    for(fault=0;fault<=3;fault++)for(u32 order=0;order<=2;order++)for(int head=0;head<2;head++) {
        struct sipa_skb_array array={0};
        struct sipa_skb_receiver r={.dev=&r,.fill_array={&array}};
        pages=tracked=record_live=maps=added=at_head=0;
        sipa_alloc_mem(&r,0,order,head);
        assert(maps==(fault==0 || fault==3));
        if(!fault) {
            assert(pages==1 && tracked && record_live && added==1 && at_head==head);
            assert(array.mem_list.next==&record.list && record.size==(PAGE_SIZE<<order));
            assert(record.dma_addr==0x8000 && record.page==&pool);
            __free_pages(record.page,order);
        } else assert(!pages && !added);
        /* Device release must never encounter a record freed outside devres. */
        if(tracked) { assert(record_live);devm_kfree(r.dev,&record); }
        assert(!tracked && !record_live && !pages);
    }
    struct sipa_skb_receiver empty={0};
    sipa_alloc_mem(&empty,0,0,false);
    return 0;
}
