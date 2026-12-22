"""No file inputs. Emit a fictional, clearly marked dashboard to stdout."""
from datetime import datetime, timedelta
import json
import sys
from snapshot import BEIJING, SOURCE_MARK, START, build

NOW = datetime(2099, 2, 3, 10, tzinfo=BEIJING)
DAY = '2099-02-03'
URL = 'https://github.com/fictional-radar-demo/example/issues/1'


def data():
    issue = dict(topic='字幕', verdict='观察', problem='片段拼接后字幕错位',
                 alternative='手动对齐', payment='尚未核实', next='复核样片',
                 links=[['演示依据',URL]])
    leads = [dict(title='Subtitle sample '+str(i), excerpt='示例摘要',
                  published=(NOW-timedelta(hours=i+1)).isoformat(),
                  state='open', source='甲站' if i%2 else '乙站',
                  url=URL[:-1]+str(i+1)) for i in range(125)]
    leads.append(dict(leads[0], title='Archive sample', published='2099-01-21T08:00:00+08:00',
                      url='https://example.invalid/omitted',excerpt='user@example.invalid'))
    val = dict(started=2,finished=1,pricing=1,signups=1,testers=1,yes_19=1,maybe=0,no=0,feedback=0)
    product=dict(name='虚构字幕工具',group='字幕',price='免费',feature='调整时间轴',
                 complaint='',alternative='手动',url=URL,review='',recorded=DAY)
    case=dict(date=DAY,topic='字幕',url=URL,note='示例 A',question='What went wrong?',focus=True)
    return dict(mirror=True,today=DAY,clock=NOW.isoformat(),generated='2099-02-03 10:00',
                reviews=[dict(date=DAY,decision='演示 · 先核对字幕时间轴',coverage='全为虚构数据',items=[issue]),
                         dict(date='2099-02-02',decision='演示 · 暂无新结论',coverage='仅演示',items=[])],
                sources=[dict(source='甲站',started=NOW.isoformat(),ok=1,detail='private fixture')],
                leads=leads,needs=[dict(date=DAY,topic='字幕',pay='已有支出',note='逐帧对齐',source='甲站',url=URL),
                                   dict(date='2099-01-23',topic='音轨',pay='未核实付费',note='混音',source='乙站',url=URL+'1')],
                products=[product,dict(product,name='示例混音台',group='音轨',review=URL)],
                changes=[dict(name='示例混音台',date=DAY,field='功能',old='单轨',new='多轨',url=URL)],
                ideas=[dict(name='演示助手',stage='待调查',topic='字幕',target='创作者',test='试剪',
                            risk='低频',stop='缺少样本',links=[URL])],
                weekly=[[DAY,'虚构周报内容']],
                cases=[case,dict(case,topic='音轨',focus=False,note='示例 B')],
                validation=dict(synced=NOW.isoformat(),rows=[
                    dict(val,day=DAY,channel='direct',visits=5),
                    dict(val,day='2099-01-26',channel='forum',visits=3)]))


def raw(d):
    return SOURCE_MARK+START+json.dumps(d).replace('<','\\u003c').encode()+b'</script></html>'


if __name__ == '__main__':
    html=build(raw(data()),'dashboard',NOW)[1]
    sys.stdout.buffer.write(html.replace(b'Opportunity Radar', '虚构演示 · Opportunity Radar'.encode()))
