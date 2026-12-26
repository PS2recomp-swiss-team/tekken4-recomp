#include "ps2_movie_device_ring.h"
#include <cassert>
#include <cstdlib>
#include <cstdio>
#include <new>
#include <thread>
#include <vector>
#include <deque>

static std::atomic<size_t> allocations{0};
void *operator new(size_t n) { ++allocations; if (void *p = std::malloc(n)) return p; throw std::bad_alloc(); }
void operator delete(void *p) noexcept { std::free(p); }
void operator delete(void *p, size_t) noexcept { std::free(p); }

int main()
{
    {
        MovieDeviceRing<8> ring;
        int16_t pcm[40], out[20] = {};
        for (int i = 0; i < 20; ++i) pcm[2*i] = pcm[2*i+1] = int16_t(i+1);
        ring.push(pcm, 6);
        auto r = ring.mix(out, 4);
        assert(r.played == 4 && r.missing == 0 && r.queued == 2);
        for (int i=0; i<4; ++i) assert(out[2*i] == i+1 && out[2*i+1] == i+1);
        ring.push(pcm+12, 8);
        std::fill_n(out,20,int16_t(0));
        r=ring.mix(out,10);
        assert(r.played == 8 && r.missing == 2 && r.queued == 0);
        for (int i=0; i<8; ++i) assert(out[2*i] == i+7);
        assert(out[16] == 0 && out[18] == 0);
        ring.push(pcm,20); // single push larger than the ring
        std::fill_n(out,20,int16_t(0));
        r=ring.mix(out,8);
        for(int i=0;i<8;++i) assert(out[2*i] == i+13);
        ring.clear();
        assert(ring.queued()==0);
        const int16_t clip[4]={30000,-30000,30000,-30000};
        ring.push(clip,2); out[0]=out[2]=10000;out[1]=out[3]=-10000;
        r=ring.mix(out,2);
        assert(r.clipped==4 && out[0]==32767 && out[1]==-32768 && out[2]==32767 && out[3]==-32768);
        std::puts("PASS wrap, newest overflow, oversized push, empty, clear, saturation");
    }
    {
        MovieDeviceRing<4096> ring;
        std::deque<int16_t> reference;
        size_t compared=0, played=0, missing=0;
        for(size_t step=0;step<10000;++step)
        {
            const size_t pushed=step%127;
            int16_t pcm[252], out[256]={};
            for(size_t i=0;i<pushed*2;++i) { pcm[i]=int16_t((step*137+i*13)%60001-30000); reference.push_back(pcm[i]); }
            ring.push(pcm,pushed);
            const size_t requested=(step*31)%128;
            auto r=ring.mix(out,requested);
            size_t n=std::min(requested,reference.size()/2);
            assert(r.played==n && r.missing==requested-n);
            for(size_t i=0;i<requested*2;++i)
            {
                int16_t expected=0;
                if(i<n*2) {expected=reference.front();reference.pop_front();}
                assert(out[i]==expected); ++compared;
            }
            assert(r.queued==reference.size()/2);
            played+=r.played;missing+=r.missing;
        }
        std::printf("PASS exact no-overflow PCM %zu samples, played=%zu missing=%zu\n",compared,played,missing);
    }
    {
        static MovieDeviceRing<48000u*8u> ring;
        int16_t pcm[9600]={},out[960]={};
        size_t oldSamples=0, oldRead=0;
        const size_t before=allocations.load();
        for(size_t i=0;i<2000;++i)
        {
            ring.push(pcm,4800);
            oldSamples+=9600;
            if((oldSamples-oldRead)/2>48000u*8u) oldRead=oldSamples-48000u*8u*2u;
            assert(ring.queued()<=48000u*8u);
        }
        for(size_t i=0;i<800;++i) ring.mix(out,480);
        assert(allocations.load()==before);
        std::printf("PASS no endpoint 200s: old vector bytes=%zu; new storage bytes=%zu; push+callback allocations=0\n",oldSamples*sizeof(int16_t),sizeof(ring));
    }
    {
        MovieDeviceRing<1024> ring;
        std::atomic<bool> done{false};
        std::thread producer([&] {
            int16_t pcm[64];
            for(int j=0;j<50000;++j)
            {
                for(int i=0;i<32;++i) { const int16_t a=int16_t(1+(j*32+i)%30000);pcm[2*i]=a;pcm[2*i+1]=int16_t(-a); }
                ring.push(pcm,32);
            }
            done.store(true);
        });
        size_t reads=0;
        do
        {
            int16_t out[128]={};
            auto r=ring.mix(out,64);
            assert(r.played+r.missing==64 && r.queued<=1024);
            for(int i=0;i<64;++i) assert(out[2*i]==-out[2*i+1]);
            ++reads;
        }while(!done.load());
        producer.join();
        std::printf("PASS concurrent overwrite: 1600000 produced frames, %zu callbacks, no torn stereo\n",reads);
    }
    std::puts("all passed");
}
