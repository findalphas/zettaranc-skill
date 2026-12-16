(() => {
  "use strict";
  const {h,div,plain,btn,api,fmt,tag,row,stack,empty}=Desk;
  function spark(values,ink="#0b8172"){
    if(values.length<2)return null;
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
    svg.setAttribute("viewBox","0 0 100 40");svg.setAttribute("preserveAspectRatio","none");svg.setAttribute("class","spark");svg.setAttribute("aria-hidden","true");
    const lo=Math.min(...values),hi=Math.max(...values);
    const series=values.map((v,i)=>[1+i*98/(values.length-1),lo===hi?22:34-28*(v-lo)/(hi-lo)]);
    for(const fill of [true,false]){
      const path=document.createElementNS(ns,"path");
      path.setAttribute("d","M"+series.join(" L")+(fill?" L99,40 L1,40Z":""));
      path.setAttribute("fill",fill?ink:"none");
      if(fill)path.setAttribute("opacity",".09");
      else {path.setAttribute("stroke",ink);path.setAttribute("stroke-width","2");path.setAttribute("stroke-linejoin","round")}
      svg.append(path);
    }
    return svg;
  }
  const ma=(p,i,n)=>i+1<n?null:p.slice(i+1-n,i+1).reduce((s,x)=>s+x.c,0)/n;
  const amount=n=>n>=1e8?fmt(n/1e8)+"亿":n>=1e4?fmt(n/1e4)+"万":fmt(n,0);
  function plot(points,symbol,small){
    const canvas=h("canvas",{tabIndex:0,role:"img","aria-label":symbol+" 日 K 线，用左右方向键逐日查看，Home、End 跳转首尾"});
    const readout=div("chart-readout"),tools=div("chips"),legend=div("row sub");
    const detail=div("sub"), frame=div(small?"compact":"");
    const ma5=points.map((p,i)=>ma(points,i,5)),ma20=points.map((p,i)=>ma(points,i,20));
    let size=small?25:60,focus=null,step,first;
    function set(n){
      size=n;focus=null;
      for(const b of tools.children){const on=Number(b.value)===n;b.classList.toggle("active",on);b.setAttribute("aria-pressed",String(on))}
      draw();
    }
    for(const n of [25,60,120,480]){
      if(n===120&&points.length<=60||n===480&&points.length<=120)continue;
      const b=btn(n===480?"近 "+points.length+" 日":n+" 日",()=>set(n));b.value=n;tools.append(b);
    }
    const col=p=>p.c>=p.o?"#d3574c":"#0d9879";
    function draw(){
      const w=canvas.clientWidth,H=canvas.clientHeight;
      if(!w||!H)return;
      const dpr=Math.min(3,devicePixelRatio||1);
      canvas.width=Math.round(w*dpr);canvas.height=Math.round(H*dpr);
      const g=canvas.getContext("2d");g.scale(dpr,dpr);
      first=Math.max(0,points.length-size);
      const data=points.slice(first),n=data.length;
      const decimals=Math.max(...data.map(p=>p.h))<3?3:2;
      const label=price=>fmt(price,decimals);
      const wide=Math.max(...data.map(p=>label(p.h).length));
      const right=w-Math.max(45,wide*7.1+8),bottom=H-25,vol=Math.round(H*.17),a=bottom-vol-16;
      step=(right-4)/n;
      const low=Math.min(...data.map(p=>p.l),...ma5.slice(first).filter(Boolean),...ma20.slice(first).filter(Boolean));
      const high=Math.max(...data.map(p=>p.h),...ma5.slice(first).filter(Boolean),...ma20.slice(first).filter(Boolean));
      const unit=(high-low)||Math.max(.001,low*.02);
      const x=i=>4+(i+.5)*step,y=v=>26+(high-v)/unit*(a-51);
      const maxVol=Math.max(1,...data.map(p=>p.v));
      const line=(x1,y1,x2,y2,color,stroke=1)=>{
        g.strokeStyle=color;g.lineWidth=stroke;g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
      };
      const text=(str,X,Y,ink="#667679",align="left")=>{
        g.textBaseline="middle";g.textAlign=align;g.fillStyle=ink;g.fillText(str,X,Y);
      };
      g.font='11px "Segoe UI","Microsoft YaHei",sans-serif';
      for(let i=0;i<=4;i++){
        const v=high-unit*i/4,Y=y(v);
        line(2,Y,right,Y,"#e7edee");text(label(v),w-1,Y,"#647578","right");
      }
      const ticks=Math.max(2,Math.floor(right/85));
      for(let i=0;i<=ticks;i++){
        const index=Math.round((n-1)*i/ticks);
        text(data[index].date.slice(5),Math.max(20,Math.min(x(index),right-15)),H-9,"#677879","center");
      }
      const body=Math.max(1,Math.min(19,step*.65));
      const marks=[];
      line(2,bottom-vol-6,right,bottom-vol-6,"#e7edee");
      line(2,bottom,right,bottom,"#e7edee");
      data.forEach((p,i)=>{
        const X=x(i),v=p.v/maxVol*vol,color=col(p),m=p.events?.[0];
        line(X,y(p.h),X,y(p.l),color,step>5?1.2:1);
        g.fillStyle=color;g.fillRect(X-body/2,Math.min(y(p.o),y(p.c)),body,Math.max(1.2,Math.abs(y(p.c)-y(p.o))));
        g.globalAlpha=.64;g.fillRect(X-body/2,bottom-v,body,v);g.globalAlpha=1;
        if(m||p.key){
          const bad=m&&/失效|到期/.test(m.event);
          marks.push([X,bad||p.key?y(p.h)-12:y(p.l)+12,m?(bad?"×":m.event.split(" ")[0]):"K",
            m?(bad?"#bd453b":"#116b61"):"#536cb4",bad||!!p.key]);
        }
        if(p.signal&&p.signal.line!=null&&p.signal.line>=low-unit*.07&&p.signal.line<=high+unit*.07){
          g.setLineDash([4,2]);line(X-step*.5,y(p.signal.line),X+step*.5,y(p.signal.line),"#a5600f",1.5);g.setLineDash([]);
        }
      });
      for(const [series,color] of [[ma5,"#d08a30"],[ma20,"#6075c0"]]){
        for(let i=1;i<n;i++)if(series[first+i-1]!=null)line(x(i-1),y(series[first+i-1]),x(i),y(series[first+i]),color,1.55);
      }
      g.font='bold 11px "Segoe UI","Microsoft YaHei",sans-serif';
      const occupied=[];
      for(const [X,Y,word,color,up] of marks){
        const width=g.measureText(word).width+8, L=Math.max(width/2,Math.min(right-width/2,X));
        let mid=Y;
        for(let t=0;t<5&&occupied.some(([u,v,d])=>Math.abs(u-L)<(d+width)/2+1&&Math.abs(v-mid)<16);t++)mid+=up?-17:17;
        if(mid<7||mid>a+6)continue;
        occupied.push([L,mid,width]);
        g.fillStyle=color;g.fillRect(L-width/2,mid-7,width,15);
        text(word,L,mid+.6,"#fff","center");
      }
      const index=focus??points.length-1,p=points[index];
      if(focus!=null){
        g.setLineDash([3,3]);line(x(index-first),3,x(index-first),bottom,"#496a69");line(1,y(p.c),right,y(p.c),"#496a69");g.setLineDash([]);
      }
      readout.replaceChildren(plain(p.date,"strong"),...["o","h","l","c","v"].map((k,i)=>
        plain(["开 ","高 ","低 ","收 ","量 "][i]+(i===4?amount(p.v):label(p[k])))));
      legend.replaceChildren(h("span",null,plain("","legend-line"),"MA5  "+label(ma5[index])),
        h("span",null,plain("","legend-line blue"),"MA20  "+label(ma20[index])),plain("K  关键 K"),plain("×  失效或到期"));
      detail.textContent=[p.stage,p.key?.kind,...(p.events||[]).map(v=>v.event+" · 参考位 "+label(v.line)),
        p.signal?"防线 "+label(p.signal.line):null].filter(Boolean).join("　")||"该日没有可用的结构标记";
    }
    canvas.addEventListener("pointermove",event=>{
      focus=first+Math.max(0,Math.min(points.length-first-1,Math.floor((event.offsetX-4)/step)));draw();
    });
    canvas.addEventListener("pointerleave",()=>{focus=null;draw()});
    canvas.addEventListener("keydown",e=>{
      if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
      e.preventDefault();
      focus=e.key==="Home"?first:e.key==="End"?points.length-1:Math.min(points.length-1,Math.max(first,(focus??points.length-1)+(e.key==="ArrowLeft"?-1:1)));draw();
    });
    frame.append(div("chart-top",readout,tools),div("chartbox",canvas),div("chart-top",legend),detail);
    let mounted=false;
    const observer=new ResizeObserver(()=>{if(canvas.isConnected){mounted=true;draw()}else if(mounted)observer.disconnect()});
    requestAnimationFrame(()=>{observer.observe(canvas);set(size)});
    return frame;
  }
  async function quote(ctx,s,small=false){
    const q=div("quote",h("strong",null,s.symbol),plain(fmt(s.close),"price"),Desk.signed(s.change_pct),tag(s.stage));
    const top=div("chart-top",q,small?btn(["个股研究",Desk.icon("right",15)],()=>Desk.go("stock",{id:s.id}),"quiet"):plain(s.benchmark+" · "+s.basis,"muted"));
    const body=div("stack",top);
    if(!ctx.report.evidence_lock){body.append(div("note","本期未封存日线，可查阅原报告。"));return {body}}
    const info=await api("desk.chart",{archive:ctx.archive,name:ctx.day,id:s.id});
    if(info.warning)body.append(div("note caution",info.warning));
    body.append(plot(info.points,s.symbol,small));
    return {body,info};
  }
  Object.assign(Desk,{quote,spark});
})();
