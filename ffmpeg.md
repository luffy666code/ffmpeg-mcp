name: FFmpeg Video & Audio Processing
note: Provides video and audio metadata reading, format conversion, compression, trimming, merging, audio extraction, frame extraction, subtitle burning, scaling, video overlay, thumbnail generation, and media file search — all powered by FFmpeg. The runtime package bundles platform-native FFmpeg and FFprobe, so users do not need to install FFmpeg separately.
command: {$McpPath}ffmpeg{$System}
args:
env:
tag: Video Processing
type: mcp
version: 1.0.0
changelog: Initial release — combines core capabilities from ffmpeg-mcp-lite with video search, scaling, overlay, and merging ideas from video-creator/ffmpeg-mcp; adds cross-platform Runtime Manager for Windows and Kylin Linux x86_64.