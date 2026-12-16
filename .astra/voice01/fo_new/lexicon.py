from pathlib import Path
import sys,json,hashlib
o=Path(__file__).resolve().parent
sys.path.insert(0,str(o/'deps'))
import onnxruntime as rt
from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig
def load_model(key):
 p=o/'models'/('ru_RU-'+key+'-medium.onnx')
 assert hashlib.sha256(p.read_bytes()).hexdigest()=={'denis':'879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841','dmitri':'9ed9941bac7373f2ec1be36627e0e71a349a59ca5522d4363fd50701db05193a'}[key]
 rt.set_seed(154)
 return PiperVoice.load(p)
lines=['Минус полтора.','Минус три.','Ноль.','Один.','Сто двадцать.','Два.','Три.','Четыре.','Пять.','Шесть.','Семь.','Восемь.','Девять.','Центровка,','Проверены.','Проверены, риски совмещены.','Справа закрыта.','Выпущена, закрылки,','Выпущены, три зелёных горят, кран нейтрально.','Выпущена, табло горят.','Блин.','Ой, забыл.','Опа!','Секунду.','Так.','Отключены, табло горят.','Давление,','Обогрев пэ пэ дэ включён, готов.','Убраны, табло не горят.','Эр вэ включены.','Задатчик,','Стабилизатор ноль.','Согласовано.','Включён.','Включены.','Включён, проверен.','Масса,','Тормоза проверены, исправны.','Выпускаю шасси.','Шасси выпущено.','Кран шасси нейтрально установлен.','Шасси убираю.','Давление десять тринадцать установлено.','Справа впереди свободно, к рулению готов.']
ids=[*range(1,38),*range(181,188)]
texts=dict(zip(ids,lines,strict=True))
if __name__=='__main__':
 v=load_model('denis')
 for i,x in texts.items():print(i,' '.join(''.join(u) for u in v.phonemize(x)))
