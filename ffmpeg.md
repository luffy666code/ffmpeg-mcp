name: FFmpeg视频音频处理
note: 基于FFmpeg提供视频和音频信息读取、格式转换、压缩、裁剪、拼接、音频提取、视频抽帧、字幕烧录、缩放、视频叠加、缩略图生成和媒体文件查找等能力，运行包内置对应系统的FFmpeg和FFprobe，无需用户单独安装FFmpeg。
command: {$McpPath}ffmpeg{$System}
args:
env:
tag: 视频处理
type: mcp
version: 1.0.0
changelog: 首次封装；融合ffmpeg-mcp-lite核心能力与video-creator/ffmpeg-mcp的视频查找、缩放、叠加和拼接思路；新增Windows和麒麟Linux x86_64跨平台Runtime Manager。