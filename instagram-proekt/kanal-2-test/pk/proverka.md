# Проверка ПК, канал 2 (24.12 18:07)

- **OK** nvidia-smi: NVIDIA GeForce RTX 5070 Ti Laptop GPU, 621.47, 0 %, 0 MiB, 12227 MiB
- **OK** ffmpeg: `C:\Users\Aleks\AppData\Local\hermes\tools\ffmpeg-9.0.1-win32-x64\bin\ffmpeg.EXE`
- **OK** кодировщик h264_nvenc
- **OK** фильтр scale_cuda
- **OK** декодирование -hwaccel cuda
- **OK** пробное кодирование h264_nvenc
- **НЕТ** faster_whisper (расшифровка речи) в C:\Users\Aleks\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe: не установлен в этом Python
- **НЕТ** numba (математика по звуку (numba CUDA)) в C:\Users\Aleks\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe: не установлен в этом Python
- **OK** Claude Code на ПК: `C:\Users\Aleks\.local\bin\claude.EXE`
- **OK** папка исходников `D:\СА\Контент-завод\Insta\рыба`
  - ._IMG_4963.MOV, 0 МБ, 23.12 14:50
  - ._IMG_4975.MOV, 0 МБ, 23.12 14:50
  - ._IMG_4966.MOV, 0 МБ, 23.12 14:50
  - ._IMG_4973.MOV, 0 МБ, 23.12 14:50
  - ._IMG_4971.MOV, 0 МБ, 23.12 14:50

Ветка клона на ПК: `main`. Смотритель подтягивает и отправляет именно её.

Вшивание субтитров и усиление звука на GPU не идут в принципе (libass, звуковые фильтры ffmpeg): это не проверяется, решение по ним принимает Саша.
