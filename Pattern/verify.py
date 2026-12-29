"""패턴 생성기 출력 전용 검사. 외부 Python 패키지는 필요하지 않다."""
import json
import subprocess
from fractions import Fraction


def require(ok, message):
    if not ok:
        raise ValueError('검증 실패 · ' + message)


def check_fields(actual, expected):
    for key, val in expected.items():
        require(actual.get(key) == val, f'{key} 기대 {val}, 기록 {actual.get(key)}')


def verify(probe, path, seconds, peak, avg):
    def read(*options):
        result = subprocess.run([str(probe), '-v', 'error', *options, str(path)],
                                capture_output=True, check=True)
        require(not result.stderr, result.stderr.decode('utf-8', 'replace')[:300])
        return result.stdout

    info = json.loads(read('-show_streams', '-show_format', '-of', 'json'))
    streams = info.get('streams', [])
    require(len(streams) == 2, '영상 1개와 오디오 1개 필요')
    check_fields(streams[0], dict(index=0, codec_name='hevc', profile='Main 10',
                 width=3840, height=2160, pix_fmt='yuv420p10le', color_space='bt2020nc',
                 color_range='tv', color_transfer='smpte2084', color_primaries='bt2020',
                 time_base='1/1000', r_frame_rate='30/1'))
    check_fields(streams[1], dict(index=1, codec_name='aac', profile='LC',
                 channels=2, sample_rate='48000', time_base='1/1000'))
    frames = json.loads(read('-select_streams','v:0','-read_intervals','%+#6',
                             '-show_frames','-of','json')).get('frames', [])
    require(bool(frames), '첫 프레임 디코딩 실패')
    side = {x['side_data_type']:x for x in frames[0].get('side_data_list', [])}
    master = side.get('Mastering display metadata', {})
    for key, value in dict(red_x=34000,red_y=16000,green_x=13250,green_y=34500,
                           blue_x=7500,blue_y=3000,white_point_x=15635,white_point_y=16450,
                           min_luminance=5,max_luminance=100000000).items():
        scale = 10000 if key.endswith('luminance') else 50000
        require(key in master and Fraction(master[key]) == Fraction(value,scale),
                '마스터링 정보 ' + key)
    cll = side.get('Content light level metadata', {})
    if cll or peak:
        check_fields(cll, dict(max_content=peak, max_average=avg))

    # B 프레임이 있으므로 스트림별 표시 순서로 검사한다.
    pts = ([], [])
    for line in read('-show_entries','packet=stream_index,pts','-of','csv=p=0').splitlines():
        if line.strip():
            idx, p = line.split(b',')[:2]
            pts[int(idx)].append(int(p))
    packets = (seconds*48000+1023)//1024
    for name, values, count, step in [('영상',pts[0],seconds*30,100),
                                      ('AAC',pts[1],packets,64)]:
        require(len(values)==count, f'{name} 패킷 {len(values)} / {count}')
        values.sort()
        for i, value in enumerate(values):
            expected = (i*step+1)//3
            if value != expected:
                raise ValueError(f'검증 실패 · {name} PTS[{i}] {value}ms / {expected}ms')
    duration = float(info['format']['duration'])
    require(abs(duration-packets*1024/48000)<=0.00101, f'MKV 길이 {duration}초')
    print(f'검증 통과 · {duration:.3f}초 · 영상 {seconds*30} · AAC {packets} · PTS 최대 오차 0ms · HDR10',flush=True)
