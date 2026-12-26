// UMBRA. Procedural 3D short. stdout is an RGB24 stream at 24 frames/s.
// Build on macOS with clang++ -std=c++17 -O3 -ffast-math umbra.cpp -o umbra
#include <dispatch/dispatch.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
using namespace std;
using F=float;
constexpr F tau=6.28318530718f, pi=tau/2;
struct V {
    F x,y,z;
    V operator+(V b) const{return {x+b.x,y+b.y,z+b.z};}
    V operator-(V b) const{return {x-b.x,y-b.y,z-b.z};}
    V operator-() const{return {-x,-y,-z};}
    V operator*(V b) const{return {x*b.x,y*b.y,z*b.z};}
    V operator*(F s) const{return {x*s,y*s,z*s};}
    V operator/(F s) const{return *this*(1/s);}
    void operator+=(V b){*this=*this+b;}
};
constexpr V up{0,1,0}, white{1,1,1}, warm{1,.668,.360}, ice{.36,.762,1.06};
F dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
V cross(V a,V b){return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};}
F sq(F v){return v*v;}
F norm(V a){return sqrtf(dot(a,a));}
V unit(V a){return a*(1/norm(a));}
V sun=unit({.83,.34,-.445});
F sat(F x){return max(0.f,min(x,1.f));}
F smooth(F x){return x*x*(3-2*x);}
F ramp(F a,F b,F t){return smooth(sat((t-a)/(b-a)));}
template<class T>T mix(T a,T b,F x){return a+(b-a)*x;}
uint32_t seed=146798;
F rnd(){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return (seed>>8)/16777216.f;}
constexpr int N=128;
static F field[N*N*N];
F noise(V p){
    F a=floorf(p.x),b=floorf(p.y),c=floorf(p.z);
    F u=smooth(p.x-a),v=smooth(p.y-b),w=smooth(p.z-c);
    int i=int(a)&127,j=int(b)&127,k=int(c)&127;
    int m=(i+1)&127,l=((j+1)&127)*N,h=((k+1)&127)*N*N;
    k*=N*N; j*=N;
    auto val=[&](int t){return mix(field[i+t],field[m+t],u);};
    return mix(mix(val(k+j),val(k+l),v),mix(val(h+j),val(h+l),v),w);
}
F fbm(V p,int n=5){
    F tot=0,g=.56;
    for(int i=0;i<n;i++){tot+=noise(p)*g;g*=.508f;p=p*2.043f;}
    return tot;
}
struct Particle{V p;F radius,phase;};
vector<Particle> stars,gravel;
struct Ring{F a;V col;};
constexpr int countR=16384;
Ring rings[countR];
Ring integral[countR+1];
void seedScene(){
    for(auto &v:field)v=2*rnd()-1;
    for(int i=0;i<21000;i++){
        F t=rnd()*tau,y=2*rnd()-1,e=sqrtf(1-y*y);
        stars.push_back({{cosf(t)*e,y,sinf(t)*e},rnd(),rnd()});
    }
    for(int i=0;i<38000;i++){
        F t=rnd()*tau,r=1.52f+.94f*rnd();
        gravel.push_back({{cosf(t)*r,.021f*(rnd()-.5f),sinf(t)*r},(.00007f+.0015f*powf(rnd(),9)),rnd()});
    }
    for(int i=0;i<countR;i++){
        F r=1+F(i)/countR*1.6f;
        F bands=fbm({r*37,3,0},6),fine=noise({r*950,12,3}),dots=rnd();
        F alpha=.48f*ramp(1.26,1.57,r)+.54f*ramp(1.51,1.54,r)-.41f*ramp(1.90,1.92,r);
        alpha*=1-.973f*ramp(1.924,1.929,r)*ramp(2.010,2.004,r);
        alpha*=1-.85f*ramp(2.272,2.278,r)*ramp(2.3,2.292,r);
        alpha*=ramp(2.382,2.365,r);
        alpha+=.73f*ramp(2.423,2.425,r)*ramp(2.43,2.428,r);
        alpha*=.79f+.32f*bands+.2f*fine+.23f*(dots-.5f);
        V tone=mix(V{.64,.38,.21},V{.86,.85,.78},sat(.56f+bands*.63f-.22f*sinf(r*12)));
        rings[i]={sat(alpha),tone*(.855f+.26f*fine+.27f*bands+.1f*dots)};
        integral[i+1]={integral[i].a+rings[i].a,integral[i].col+rings[i].col*rings[i].a};
    }
}
Ring ring(F r,F width){
    if(r<1.25f||r>=2.44f)return {0,{}};
    // Integrate fine ring divisions over each pixel's projected footprint.
    F i=(r-1)*(countR/1.6f);
    F halfWidth=clamp(width*(countR/3.2f),.6f,160.f);
    auto area=[](F pos){
        int k=int(pos);
        F a=rings[k].a*(pos-k);
        return Ring{integral[k].a+a,integral[k].col+rings[k].col*a};
    };
    Ring a=area(i-halfWidth),b=area(i+halfWidth);
    F d=b.a-a.a;
    return d>1e-4f?Ring{d/(2*halfWidth),(b.col-a.col)/d}:Ring{0,{}};
}
struct Camera{
    int shot,width,height,frame;
    F s,t,dist,fov,ox,oy,roll;
    V v,x,y,origin,moon;
    F moonR,expose,fade,flare,sunX,sunY;
    vector<V> sky;
    vector<unsigned char> rgb;
    Camera(int sh,int w,int fr):shot(sh),width(w),height(w*9/16),frame(fr){
        s=(frame+.5f)/96; t=s*4;
        F az=0,el=.2;
        expose=1; fade=1; moonR=0;
        if(sh==1){
            az=-.49f+.204f*s;el=.25f+.058f*s;dist=6.26f-.83f*s;
            ox=.675f-.06f*s;oy=.018;roll=.255f-.041f*s;fov=.295;
            fade=ramp(0,.17,s);
        } else if(sh==2){
            az=.47f+.275f*s;el=.079f-.058f*s;dist=2.995f-.419f*s;
            ox=-1.28f-.092f*s;oy=.255f+.171f*s;roll=.285f+.06f*s;fov=.27;
        } else if(sh==3){
            az=1.96f+.124f*s;el=-.176f+.085f*s;dist=4.19f-.20f*s;
            ox=1.17f-.32f*s;oy=.26f;roll=-.33f+.097f*s;fov=.231f;
            moonR=.204f;
        } else if(sh==6){
            az=.012f+.148f*s;el=.22f-.045f*s;dist=4.315f-.33f*s;
            ox=-1.01f-.04f*s;oy=.10f;roll=.165f+.125f*s;fov=.207f;
            moonR=.182f;
        } else if(sh==4){
            dist=3.59f-.077f*s;roll=-.29f+.084f*s;fov=.156f;
            ox=.005f;oy=-1.f/sqrtf(dist*dist-1)/fov-.046f;
        } else {
            az=2.88f-.244f*s;el=.49f-.084f*s;dist=5.39f+1.52f*s;
            ox=-.286f+.172f*s;oy=.025f;roll=-.245f+.032f*s;fov=.279;
            moonR=.117f;
            fade=ramp(1,.79,s);
        }
        v={sinf(az)*cosf(el),sinf(el),cosf(az)*cosf(el)};
        if(sh==4){
            F alpha=asinf(1/dist)+.148f*(s-.548f);
            v=-sun*cosf(alpha)+unit(up-sun*sun.y)*sinf(alpha);
        }
        V r=unit(cross(up,v)),u=cross(v,r);
        x=r*cosf(roll)-u*sinf(roll);y=r*sinf(roll)+u*cosf(roll);
        origin=v*dist;
        if(moonR>0){
            F a=sh==3?(-.179f+.262f*s):sh==6?(.234f-.248f*s):.94f+.092f*s;
            V tilt=sh==3?u*(-.033f):sh==6?u*(-.035f):u*.07f;
            moon=unit(v*cosf(a)+r*sinf(a)+tilt)*(sh==5?2.78f:2.725f);
        }
        F front=-dot(sun,v);
        flare=front>0?ramp(-.008,.008,sqrtf(max(0.f,1-front*front))-1/dist):0;
        sunX=ox+dot(x,sun)/front/fov;sunY=oy+dot(y,sun)/front/fov;
        rgb.resize(size_t(width)*height*3);
    }
    V ray(F px,F py)const{return unit(x*((px-ox)*fov)+y*((py-oy)*fov)-v);}
    V nebula(V d)const{
        V p=d*3.35f+V{14,24,72};
        F tex=fbm(p*1.72,7),w=dot(d,unit({-.25f,.83f,-.23f}));
        F n=fbm(p*2.82f+V{.6f,1.1f,.9f}*tex,7);
        F dust=expf(-2.35f*fabsf(w+.35f*tex-.061f));
        F light=sq(dust)*(.25f+sat(.38f+tex*.74f+n*.92f));
        V tint=mix(V{.018,.042,.068},V{.128,.063,.033},ramp(-.35,.45,fbm(p*.77f,4)+.17f*n));
        return V{.0032,.0061,.013}+tint*(light*(.32f+.68f*ramp(-.53,.38,n)));
    }
    void environment();
    V shade(F a,F b,int pixel)const;
};


void Camera::environment(){
    const int W=width,H=height;
    sky.resize(W*H);
    // The low-frequency part of the stellar background is evaluated on a coarse ray grid.
    int w=W/4+2,h=H/4+2;
    vector<V> bg(w*h);
    for(int j=0;j<h;j++)for(int i=0;i<w;i++)
        bg[j*w+i]=nebula(ray((8.f*i-W)/H,1-8.f*j/H));
    for(int j=0;j<H;j++)for(int i=0;i<W;i++){
        int k=(j/4)*w+i/4;
        F a=(i%4)*.25f,b=(j%4)*.25f;
        sky[j*W+i]=mix(mix(bg[k],bg[k+1],a),mix(bg[k+w],bg[k+w+1],a),b);
    }
    for(auto &star:stars){
        F z=-dot(star.p,v); if(z<=0)continue;
        F u=.5f*(W+H*(ox+dot(star.p,x)/(fov*z)));
        F b=.5f*H*(1-oy-dot(star.p,y)/(fov*z));
        if(u<-8||u>=W+8||b<-8||b>=H+8)continue;
        F bright=powf(star.radius,11);
        V power=mix(ice,V{1.25,.81,.50},star.phase)*(.041f+.34f*sq(star.radius)+bright*2.41f);
        F size=.385f+.39f*bright;
        int r=bright>.52f?7:2;
        for(int py=max(0,int(b)-r);py<=min(H-1,int(b)+r);py++)
        for(int px=max(0,int(u)-r);px<=min(W-1,int(u)+r);px++){
            F q=sq(px+.5f-u)+sq(py+.5f-b);
            sky[py*W+px]+=power*(expf(-q/(2*size*size))+.017f*bright*expf(-q*.145f));
        }
    }
}
V surface(V n,F time){
    // Parallel cloud belts, a sheared velocity field and a rolling polar eddy.
    F phi=time*.039f+.095f*sinf(n.y*13.f);
    V p{n.x*cosf(phi)-n.z*sinf(phi),n.y,n.x*sinf(phi)+n.z*cosf(phi)};
    F turb=fbm(p*7,5);
    F flow=fbm(p*V{15,72,15}+V{turb*.72f,turb*1.9f,turb*.85f},5);
    F h=p.y+.033f*turb+.0125f*flow;
    F band=fbm({h*19,1,1},4);
    F fine=fbm(p*V{58,435,58}+V{flow*1.5f,turb*6.5f,flow*1.5f},4);
    F streak=noise({h*347.f,3+turb,4+fine});
    F ivory=sat(.36f+.3f*band+.27f*flow+.23f*turb+.21f*fine+.11f*streak);
    V hue=mix(V{.021,.078,.115},V{.19,.449,.495},ramp(-.57,.31,band+.24f*turb));
    F amber=ramp(.035,.086,fabsf(h+.08f))*ramp(.195,.1,fabsf(h+.08f));
    hue=mix(hue,V{.68,.35,.179},.82f*amber+.113f);
    return mix(hue,V{.93,.839,.67},ramp(.235f,.823f,ivory))*mix(.65f,1.35f,ivory);
}
F moonDetail(V n){
    F f=fbm(n*5.f,6),ridge=fabsf(noise(n*23.96f));
    return .63f+.37f*f+.113f*ridge+.19f*noise(n*47.f)+.123f*noise(n*147.f);
}
V Camera::shade(F a,F b,int pixel)const{
    V d=ray(a,b);
    F align=dot(sun,d);
    F t0=-dot(origin,d);
    V closest=origin+d*t0;
    F rad=norm(closest);
    F solid=1000;
    V col=sky[pixel];
    if(rad<1){
        solid=t0-sqrtf(1-rad*rad);
        V n=origin+d*solid;
        F nl=dot(n,sun), mu=-dot(n,d);
        F shadow=1;
        if(n.y<0){
            F rr=norm(n-sun*(n.y/sun.y));
            shadow=1-.78f*ring(rr,.007f).a;
        }
        F limb=expf(-13.f*mu);
        F edge=ramp(-.107f,.14f,nl),air=ramp(-.205f,.51f,nl);
        F direct=sqrtf(max(0.f,nl))*edge;
        V reflected=V{.013,.031,.056}*(.71f-.55f*n.y);
        V band=surface(n,t+(shot-1)*4);
        col=band*(V{1.45,1.145,.921}*(shadow*direct)+reflected);
        col+=V{.0016,.003,.006}*(.8f+.2f*n.y);
        col+=V{.044,.218,.357}*((.025f+air)*sq(1-mu)*(.62f+.38f*shadow));
        col+=ice*(limb*(.2f+air*2.5f));
        if(shot==4){
            F angular=expf(-17.f*(1-align));
            col+=warm*(limb*angular*3.9f);
        }
    } else {
        F halo=.081f+1.67f*ramp(-.18,.64,dot(closest,sun));
        F h=rad-1;
        col+=ice*(halo*(.515f*expf(-h*130)+.057f*expf(-h*19)));
        if(shot==4) col+=warm*(expf(-h*62-112*(1-align))*2.6f);
    }
    if(moonR>0){
        V rel=origin-moon;
        F mid=-dot(rel,d),det=sq(moonR)-dot(rel+d*mid,rel+d*mid);
        if(det>0){
            F hit=mid-sqrtf(det);
            if(hit<solid){
                solid=hit;
                V n=(rel+d*hit)/moonR;
                F alt=moonDetail(n);
                V g{alt-moonDetail(n+V{.004,0,0}),alt-moonDetail(n+V{0,.004,0}),alt-moonDetail(n+V{0,0,.004})};
                V perturbed=unit(n+g*.76f);
                F sunlit=sat(dot(perturbed,sun))*ramp(-.13,.035,dot(n,sun));
                F bounce=sat(dot(n,-unit(moon)));
                F edge=powf(sat(dot(n,d)+1),6);
                V rock=mix(V{.17,.112,.086},V{.70,.642,.552},sat((alt-.37f)*1.55f));
                col=rock*(V{1.65,1.23,.89}*sunlit+V{.032,.129,.194}*bounce+V{.009,.014,.027});
                col+=ice*(edge*.041f);
            }
        }
    }
    if(fabsf(d.y)>1e-7f){
        F t=-origin.y/d.y;
        if(t>0&&t<solid){
            V p=origin+d*t;F r=norm(p);
            if(r>1.25f&&r<2.44f){
                F width=2*fov*t/height;
                Ring layer=ring(r,width*sqrtf(1+sq(dot(p,d)/(d.y*r))));
                F dl=dot(sun,p);
                F light=dl>0?1:ramp(.98f,1.042f,dot(p,p)-dl*dl);
                F glimmer=noise(p*450+V{t*.1f,s*.6f,s*.419f})*.065f;
                F alpha=sat(layer.a*(1.14f-.37f*fabsf(d.y)));
                V fill=V{.010,.023,.044}*(.93f+.87f*ramp(2.31,1.26,r));
                V albedo=layer.col*(fill+V{1.40,1.24,1.01}*((.72f+glimmer+.23f*align)*light*(origin.y<0?.60f:1.f)));
                col=mix(col,albedo,alpha);
            }
        }
    }
    if(shot==4){
        F dx=a-sunX,dy=b-sunY;
        F q=dx*dx+dy*dy,l=sqrtf(q);
        if(rad>1)col+=V{7.2,5.69,4.17}*ramp(.064,.059,l);
        F bloom=4.446f/(1+q*92)+.26f/(1+q*5.f)+.02f;
        F spike=expf(-fabsf(dy)*96-fabsf(dx)*1.64);
        F spoke=1+.053f*noise({dx*21/(l+.004f),dy*21/(l+.004f),1});
        col+=V{1,.537,.217}*(flare*bloom*spoke)+V{.667,.661,.68}*(spike*flare);
        col+=V{.49,.21,.05}*(expf(-q*4)*(.5f+1.2f*s));
    }
    return col;
}


static inline unsigned char grade(F x,F grain){
    F a=max(x,0.f);
    return (unsigned char)(255*sat(sqrtf(1.19f*a/(a+.865f))+grain));
}
void scan(void* ptr,size_t row){
    Camera &c=*static_cast<Camera*>(ptr);
    int w=c.width,h=c.height;
    F y=1-(row+.5f)*2/h;
    uint32_t rng=278126323u*(row+9529*c.frame+3);
    for(int i=0;i<w;i++){
        F x=(2*i+1.f-w)/h;
        int k=row*w+i;
        V color=c.shade(x,y,k);
        F vignette=1-.089f*x*x-.103f*y*y;
        F light=c.fade*c.fade*vignette;
        color=color*light;
        rng=rng*1664525+1013904223;
        F grain=((rng>>16)/65535.f-.48f)*.010f;
        c.rgb[k*3]=grade(color.x,grain);
        c.rgb[k*3+1]=grade(color.y,grain);
        c.rgb[k*3+2]=grade(color.z,grain);
    }
}
void draw(Camera& c){
    const int w=c.width,h=c.height;
    auto over=[&](int x,int y,F alpha,V col){
        if(x<0||y<0||x>=w||y>=h)return;
        unsigned char* dst=&c.rgb[(x+y*w)*3];
        dst[0]=mix(F(dst[0]),col.x,alpha);
        dst[1]=mix(F(dst[1]),col.y,alpha);
        dst[2]=mix(F(dst[2]),col.z,alpha);
    };
    if(c.shot==2){
        for(auto &q:gravel){
            F radius=norm(q.p),t=c.t*.105f/powf(radius,1.5f);
            V p{cosf(t)*q.p.x+sinf(t)*q.p.z,q.p.y,-sinf(t)*q.p.x+cosf(t)*q.p.z};
            V rel=p-c.origin; F z=-dot(rel,c.v); if(z<.02f||z>1.202f)continue;
            F size=h*.5f*q.radius/(c.fov*z);
            F x=.5f*(w+h*(c.ox+dot(rel,c.x)/(c.fov*z)));
            F y=.5f*h*(1-c.oy-dot(rel,c.y)/(c.fov*z));
            if(x<0||y<0||x>=w||y>=h)continue;
            int r=int(size+1);
            for(int j=int(y)-r;j<=int(y)+r;j++)
            for(int i=int(x)-r;i<=int(x)+r;i++){
                F dx=i+.5f-x,dy=j+.5f-y,l=sqrtf(dx*dx+dy*dy);
                F f=(.35f+.65f*q.phase)*(.72f+sat((dx-dy)/(size+.5f))*.725f);
                over(i,j,ramp(size+.53f,size-.45f,l)*.84f*ramp(1.2f,.78f,z),V{204,168,131}*f);
            }
        }
    }
    if(c.shot!=1)return;
    F fade=ramp(.082f,.30f,c.s)*ramp(.98f,.81f,c.s);
    if(fade<.0001)return;
    const F unit=h*.062f;
    F start=.255f*w-unit*3.47f,top=h*.397f;
    // Geometric single-stroke lettering. Coordinates in cap heights.
    auto line=[&](F x,F y,F X,F Y){
        x=x*unit+start;X=X*unit+start;
        y=y*unit+top;Y=Y*unit+top;
        F dx=X-x,dy=Y-y,e=unit*.028f;
        for(int j=int(min(y,Y)-e-1);j<=int(max(y,Y)+e+1);j++)
        for(int i=int(min(x,X)-e-1);i<=int(max(x,X)+e+1);i++){
            F m=i+.5f-x,n=j+.5f-y;
            F t=sat((m*dx+n*dy)/(dx*dx+dy*dy+1e-5f));
            F l=sqrtf(sq(m-t*dx)+sq(n-t*dy));
            over(i,j,ramp(e+.55f,e-.55f,l)*fade,V{236,232,220});
        }
    };
    auto arc=[&](F cx,F cy,F r,F base){
        for(int k=0;k<36;k++){
            F a=base+k*pi/36,b=a+pi/36;
            line(cx+cosf(a)*r,cy+sinf(a)*r,cx+cosf(b)*r,cy+sinf(b)*r);
        }
    };
    line(0,0,0,.62);arc(.38,.62,.38,0);line(.76,0,.76,.62);
    F x=1.475f;
    line(x,1,x,0);line(x,0,x+.442f,.63);line(x+.442f,.63,x+.884f,0);line(x+.884f,0,x+.884f,1);
    x+=1.61f;
    line(x,0,x,1);line(x,0,x+.413,0);arc(x+.413,.234,.234,-pi/2);
    line(x,.468,x+.474,.468);arc(x+.474,.734,.266,-pi/2);line(x,1,x+.474,1);
    x+=1.434f;
    line(x,1,x,0);line(x,0,x+.418,0);arc(x+.418,.29,.29,-pi/2);line(x,.58,x+.418,.58);
    line(x+.365,.58,x+.72,1);
    x+=1.376f;
    line(x,1,x+.443,0);line(x+.443,0,x+.892,1);line(x+.164,.63,x+.718,.63);
}
int main(int argc,char** argv){
    if(argc!=5){fprintf(stderr,"usage: umbra shot first-frame count width\n");return 2;}
    int sh=atoi(argv[1]),n=atoi(argv[2]),frames=atoi(argv[3]),w=atoi(argv[4]);
    if(sh<1||sh>6||n<0||frames<1||n+frames>96||w<320||w>4096||w%16)return 2;
    seedScene();
    for(int i=n;i<n+frames;i++){
        Camera c(sh,w,i);
        c.environment();
        dispatch_apply_f(c.height,dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),&c,scan);
        draw(c);
        if(fwrite(c.rgb.data(),1,c.rgb.size(),stdout)!=c.rgb.size())return 1;
    }
}
