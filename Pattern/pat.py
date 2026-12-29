"""Static HDR10 test patterns. Python 3.8+ and FFmpeg with libx265."""
import math, re, shutil, struct, subprocess, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime
from collections import Counter

ROOT = Path(__file__).resolve().parent
W,H,FPS = 3840,2160,30
LIMITS = dict(solid=(0,0), ramp=(0,0), steps=(2,W), checker=(1,H), window=(1,100))

def menu():
    result = {}
    for line_no, line in enumerate((ROOT/'patterns.txt').read_text(encoding='utf-8-sig').splitlines(),1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        try:
            num,name,kind,a,b,k = [s.strip() for s in line.split('|')]
            num,a,b,k = map(int,(num,a,b,k))
            lo,hi = LIMITS[kind]
            if (num<1 or num in result or not name or not 64<=a<=940 or not 64<=b<=940
                    or not lo<=k<=hi or (kind=='solid' and a!=b)):
                raise ValueError
            result[num] = (name,kind,a,b,k)
        except (ValueError,KeyError):
            raise ValueError(f'patterns.txt {line_no}행 형식, 범위 또는 중복 번호 확인')
    if not result:
        raise ValueError('patterns.txt에 패턴이 없습니다.')
    return result

def frame(item):
    _,kind,a,b,k = item
    def row(values):
        return struct.pack(f'<{W}H', *values)
    base = struct.pack('<H',a)*W
    if kind=='solid':
        y = base*H
    elif kind in ('steps','ramp'):
        levels = W if kind=='ramp' else k
        y = row([round(a+(b-a)*(x*levels//W)/(levels-1)) for x in range(W)])*H
    elif kind=='checker':
        rows = [row([b if (x//k+i)%2 else a for x in range(W)]) for i in (0,1)]
        y = b''.join(rows[j//k%2] for j in range(H))
    else:
        dx,dy = [round(size*(1-math.sqrt(k/100))/2) for size in (W,H)]
        center = base[:2*dx]+struct.pack('<H',b)*(W-2*dx)+base[:2*dx]
        y = base*dy+center*(H-2*dy)+base*dy
    return y+struct.pack('<H',512)*(W*H//2)

def light(data):
    # PQ 절대 휘도. 동일한 행은 한 번만 계산한다.
    def nits(y):
        v = ((y-64)/876)**(32/2523)
        return 10000*(max(0,v-3424/4096)/(2413/128-2392/128*v))**(16384/2610)
    hist = Counter()
    for line,count in Counter(data[i:i+2*W] for i in range(0,2*W*H,2*W)).items():
        for code,n in Counter(struct.unpack(f'<{W}H',line)).items():
            hist[code]+=count*n
    return round(nits(max(hist))),round(sum(nits(v)*n for v,n in hist.items())/(W*H))

def silence_input(block, seconds):
    # FFmpeg 내장 AAC-LC, 48 kHz 스테레오, ADTS 한 패킷당 1024샘플.
    # 인코더 지연이나 끝 패딩으로 추가된 패킷은 반복 블록에 넣지 않는다.
    ends = [0]
    for _ in range(375):
        pos = ends[-1]
        h = block[pos:pos+7]
        if (len(h) != 7 or h[0] != 255 or h[1] & 0xf6 != 0xf0 or
                h[2] >> 2 != (1 << 4 | 3) or ((h[2] & 1) << 2 | h[3] >> 6) != 2 or h[6] & 3):
            raise ValueError(f'무음 ADTS 형식 또는 길이 오류 · 패킷 {len(ends)}')
        size = ((h[3] & 3) << 11) | (h[4] << 3) | (h[5] >> 5)
        if size <= (7 if h[1] & 1 else 9) or pos + size > len(block):
            raise ValueError(f'무음 ADTS 패킷 크기 오류 · 패킷 {len(ends)}')
        ends.append(pos + size)
    # 마지막 AAC 패킷이 요청 시간을 덮도록 한 번만 올림한다.
    repeats, tail = divmod((seconds * 48000 + 1023) // 1024, 375)
    return block[:ends[-1]] * repeats + block[:ends[tail]]

def render(num,item,seconds,verify_output=False):
    if not 10<=seconds<=3600:
        raise ValueError('길이는 10~3600초 사이의 정수입니다.')
    exe = ROOT/'ffmpeg.exe'
    if not exe.is_file():
        exe = shutil.which('ffmpeg')
    if not exe:
        raise ValueError('ffmpeg.exe를 이 폴더에 넣거나 PATH에 등록하세요.')
    if verify_output:
        probe=Path(exe).with_name('ffprobe.exe' if sys.platform=='win32' else 'ffprobe')
        if not probe.is_file():
            probe=shutil.which('ffprobe')
        if not probe:
            raise ValueError('검증을 위해 ffprobe를 FFmpeg 옆이나 PATH에 설치하세요.')
    data = frame(item)
    peak,avg = light(data)
    folder=ROOT/'output'
    folder.mkdir(exist_ok=True)
    label = re.sub(r'[^가-힣A-Za-z0-9_-]+','_',item[0])[:48]
    out=folder/f'{num:02}_{label}_HDR10_{seconds}s_{datetime.now():%Y%m%d_%H%M%S_%f}.mkv'
    params=('colorprim=9:transfer=16:colormatrix=9:hdr10=1:log-level=error:'
            'master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(100000000,5):'
            f'max-cll={peak},{avg}:sao=0:deblock=0')
    vf=('loop=loop=-1:size=1:start=0,setpts=N,'
        'setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc:range=limited')
    base=[str(exe),'-hide_banner','-loglevel','error','-n']
    print(f'{item[0]}  |  UHD HDR10  |  {seconds}초  |  MaxCLL/FALL {peak}/{avg}',flush=True)
    with TemporaryDirectory(dir=folder,prefix='pat_') as work:
        seed=Path(work)/'seed.mkv'
        audio=Path(work)/'silence.aac'
        partial=Path(work)/'render.mkv'
        print('[1/2] 1초 영상과 무음 AAC 생성',flush=True)
        subprocess.run(base+['-f','rawvideo','-pixel_format','yuv420p10le',
            '-video_size',f'{W}x{H}','-framerate',str(FPS),'-i','pipe:0',
            '-f','lavfi','-i','anullsrc=r=48000:cl=stereo:d=8',
            '-map','0:v','-vf',vf,'-frames:v',str(FPS),'-c:v','libx265',
            '-preset','ultrafast','-qp','1','-profile:v','main10','-x265-params',params,str(seed),
            '-map','1:a','-c:a','aac','-profile:a','aac_low','-b:a','128k','-f','adts',str(audio)],
            input=data,check=True)
        # 48 kHz AAC-LC 375패킷 = 8초. 연속 ADTS로 읽어 타임스탬프 누적 오차를 피한다.
        silence = silence_input(audio.read_bytes(), seconds)
        # 두 입력은 유한하다. 최종 출력에는 시간 및 패킷 종료 조건을 걸지 않는다.
        print('[2/2] 영상과 오디오 스트림 복사',flush=True)
        subprocess.run(base+['-stats','-stream_loop',str(seconds-1),'-i',str(seed),
            '-f','aac','-i','pipe:0','-map','0:v:0','-map','1:a:0','-c','copy',
            '-r:v',str(FPS),'-bsf:a','aac_adtstoasc',str(partial)],
            input=silence,check=True)
        if verify_output:
            print('영상 및 오디오 검증 중…',flush=True)
            from verify import verify
            verify(probe,partial,seconds,peak,avg)
        partial.rename(out)
    print('저장 완료',out)
    return out

def main(args):
    verify_output='--verify' in args
    args=[arg for arg in args if arg!='--verify']
    if args:
        if len(args)>2:
            raise ValueError('pat [번호] [10~3600초] [--verify]')
        items=menu()
        n=int(args[0])
        if n not in items:
            raise ValueError('등록되지 않은 번호입니다.')
        render(n,items[n],int(args[1]) if len(args)>1 else 3600,verify_output)
        return
    while True:
        try:
            items=menu()
            print('\n  UHD 3840×2160  /  30 fps  /  HDR10  /  AAC 무음\n')
            for n,item in items.items():
                print(f'  {n:>3}   {item[0]}')
            choice=input('\n패턴 번호 [0 종료 / Enter 목록 갱신] > ').strip()
            if not choice: continue
            n=int(choice)
            if not n: return
            if n not in items: raise ValueError('등록되지 않은 번호입니다.')
            seconds=int(input('길이 10~3600초 [Enter 3600초] > ').strip() or 3600)
            render(n,items[n],seconds,verify_output)
        except (ValueError,OSError,subprocess.CalledProcessError) as e:
            print('오류',e)
            if input('Enter 재시도 / 0 종료 > ').strip()=='0': return

if __name__=='__main__':
    try:
        main(sys.argv[1:])
    except (EOFError,KeyboardInterrupt):
        sys.exit(130)
    except (ValueError,OSError,subprocess.CalledProcessError) as e:
        print('오류',e)
        sys.exit(1)
