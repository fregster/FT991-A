/* Brute-force search for the ID-line checksum of new-style .SFL files.
   Usage: csum_search FILE TARGET_HEX
   Tries word sums and CRC-32 variants over several ranges of the raw and key-decoded file. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
static const uint8_t KEY[43]={30,39,27,18,17,22,25,23,36,37,41,28,13,11,6,4,3,1,2,5,7,12,14,15,24,29,32,34,42,43,8,9,10,16,19,20,21,26,31,33,40,35,38};
static uint32_t refl(uint32_t v,int n){uint32_t r=0;for(int i=0;i<n;i++){r=(r<<1)|(v&1);v>>=1;}return r;}
static uint32_t crc(const uint8_t*d,size_t n,uint32_t poly,int ref,uint32_t init){
  static uint32_t tab[256]; static uint32_t lastp=0; static int lastr=-1;
  if(poly!=lastp||ref!=lastr){lastp=poly;lastr=ref;
    for(int i=0;i<256;i++){uint32_t c;
      if(ref){uint32_t rp=refl(poly,32);c=i;for(int j=0;j<8;j++)c=(c&1)?(c>>1)^rp:c>>1;}
      else{c=(uint32_t)i<<24;for(int j=0;j<8;j++)c=(c&0x80000000u)?(c<<1)^poly:c<<1;}
      tab[i]=c;}}
  uint32_t c=init;
  if(ref){for(size_t i=0;i<n;i++)c=(c>>8)^tab[(c^d[i])&0xff];}
  else{for(size_t i=0;i<n;i++)c=(c<<8)^tab[((c>>24)^d[i])&0xff];}
  return c;}
int main(int argc,char**argv){
  FILE*f=fopen(argv[1],"rb");fseek(f,0,SEEK_END);size_t n=ftell(f);rewind(f);
  uint8_t*raw=malloc(n);fread(raw,1,n,f);fclose(f);
  uint32_t T=strtoul(argv[2],0,16);
  uint8_t*plain=malloc(n);memcpy(plain,raw,n);
  for(size_t i=0x240;i<n;i++)plain[i]=raw[i]-KEY[(i-0x240)%43];
  uint8_t*z=malloc(n);memcpy(z,raw,n);memset(z+0x200,0,0x40); /* id line zeroed */
  struct{const char*nm;const uint8_t*p;size_t len;}R[]={
    {"raw body",raw+0x240,n-0x240},{"plain body",plain+0x240,n-0x240},
    {"raw whole",raw,n},{"raw hdr+body(no id)",NULL,0},{"raw 0..0x200",raw,0x200},
    {"raw zeroed-id",z,n},{"plain whole(hdr raw)",plain,n},{"raw from 0x200",raw+0x200,n-0x200},
    {"raw body-2",raw+0x240,n-0x242},{"plain body-2",plain+0x240,n-0x242}};
  uint8_t*nh=malloc(n);memcpy(nh,raw,0x200);memcpy(nh+0x200,raw+0x240,n-0x240);R[3].p=nh;R[3].len=n-0x40;
  uint32_t polys[]={0x04C11DB7,0x1EDC6F41,0x741B8CD7,0x814141AB,0xA833982B,0x32583499,0x000000AF,0xF4ACFB13};
  int nr=sizeof(R)/sizeof(R[0]);
  for(int r=0;r<nr;r++){const uint8_t*p=R[r].p;size_t L=R[r].len;
    uint32_t s8=0,s16l=0,s16b=0,s32l=0,s32b=0,x32=0;
    for(size_t i=0;i<L;i++)s8+=p[i];
    for(size_t i=0;i+1<L;i+=2){s16l+=p[i]|(p[i+1]<<8);s16b+=(p[i]<<8)|p[i+1];}
    for(size_t i=0;i+3<L;i+=4){uint32_t w=p[i]|(p[i+1]<<8)|(p[i+2]<<16)|((uint32_t)p[i+3]<<24);s32l+=w;s32b+=__builtin_bswap32(w);x32^=w;}
    uint32_t v[]={s8,s16l,s16b,s32l,s32b,x32,~s8,-s8,~s32l,~s32b,-s32l,-s32b};
    const char*vn[]={"s8","s16l","s16b","s32l","s32b","x32","~s8","-s8","~s32l","~s32b","-s32l","-s32b"};
    for(int i=0;i<12;i++){if(v[i]==T||__builtin_bswap32(v[i])==T)printf("MATCH %s %s %08X\n",R[r].nm,vn[i],v[i]);}
    for(int pi=0;pi<8;pi++)for(int ref=0;ref<2;ref++)for(int ii=0;ii<2;ii++){
      uint32_t init=ii?0xFFFFFFFF:0; uint32_t c=crc(p,L,polys[pi],ref,init);
      uint32_t outs[]={c,~c,__builtin_bswap32(c),__builtin_bswap32(~c)};
      for(int o=0;o<4;o++)if(outs[o]==T)printf("MATCH %s crc poly=%08X ref=%d init=%08X variant=%d\n",R[r].nm,polys[pi],ref,init,o);}
  }
  printf("done %s\n",argv[1]);return 0;}
