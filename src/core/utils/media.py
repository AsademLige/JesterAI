from moviepy import VideoFileClip, CompositeVideoClip
from core.data.models.custom_sticker_model import CustomSticker
from aiogram.types import InputFile, BufferedInputFile
from core.consts.consts import Consts
from typing import BinaryIO, Optional, List
from core.consts.config import Prefs
import moviepy.video.fx as vfx
from aiogram import Bot
import tempfile
import os

prefs = Prefs()

bot = Bot(token=prefs.bot_token)


def process_media(videoIO: BinaryIO, extension: str) -> Optional[List[str]]:
    temp_input = None
    sticker_clip = None
    final_sticker = None
    final_media = None

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temp_file:
            temp_file.write(videoIO.read())
            temp_input = temp_file.name

        with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as temp_file:
            temp_sticker = temp_file.name

        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as temp_file:
            temp_media = temp_file.name

        if temp_input:
            sticker_clip = VideoFileClip(temp_input)
            sticker_clip = sticker_clip.with_effects([vfx.Resize(width=512)])

            print(f"input file meta: w:{sticker_clip.w}, h:{sticker_clip.h}, cx:{sticker_clip.w / 2}, cy:{sticker_clip.h / 2}")
            
            crop = vfx.Crop(x_center=sticker_clip.w / 2, y_center=sticker_clip.h / 2, width=512, height=512)

            sticker_clip = crop.apply(sticker_clip)
            clip_an = sticker_clip.without_audio()
            crop_an = clip_an.subclipped(0, 3)

            print(f"output file meta: w:{crop_an.w}, h:{crop_an.h}")

            final_sticker = CompositeVideoClip([crop_an])
            final_media = CompositeVideoClip([sticker_clip])

            final_sticker.write_videofile(temp_sticker, codec="libvpx-vp9", fps=24, bitrate="192K")
            final_media.write_videofile(temp_media, codec="libx264", fps=24, bitrate="400K")
            
            return [temp_sticker, temp_media]
    except Exception as e:
        print(f"convert error: {e}")
        return None
    finally:
        if final_sticker:
            final_sticker.close()
        if final_media:
            final_media.close()
        if sticker_clip:
            sticker_clip.close()
        if temp_input and os.path.exists(temp_input):
            os.remove(temp_input)


async def make_sticker_webm_video(bot: Bot, id: str) -> Optional[List[str]]:
    file_info = await bot.get_file(id)
    assert file_info.file_path
    filename, extension = os.path.splitext(file_info.file_path)
    raw_file = await bot.download_file(file_info.file_path)
    assert raw_file
    return process_media(raw_file, extension)


def get_media_by_custom_sticker(custom_sticker: CustomSticker) -> Optional[InputFile]:
    try:
        with open(custom_sticker.media_path, "rb") as output_file_handler:
            return BufferedInputFile(output_file_handler.read(), custom_sticker.sticker_id)
    except Exception as e:
        print(f"can't open file by path: {custom_sticker.media_path}")
        return None


def save_file(source: bytes, file_name: str) -> Optional[str]:
    try:
        os.chdir(Consts.MEDIA_DIR)
        full_path = os.path.join(Consts.MEDIA_DIR, f"{file_name}")
        with open(full_path, 'wb') as output_file_handler:
            output_file_handler.write(source)
        return full_path
    except Exception as e:
        print(f"Что-то пошло не так при сохранении: {e}")
        return None


def delete_file(file_path: str) -> bool:
    if os.path.exists(file_path):
        os.remove(file_path)
        print(f"file deleted: {file_path}")
        return True
    else:
        print(f"file not exist: {file_path}")
        return False
