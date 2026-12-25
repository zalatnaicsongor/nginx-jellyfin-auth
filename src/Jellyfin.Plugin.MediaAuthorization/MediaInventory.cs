using Jellyfin.Api.Controllers;

namespace Jellyfin.Plugin.MediaAuthorization;

// Pinned Jellyfin 12.4.0 built-in action methods and their *action-relative*
// route templates. The typed controller identity avoids matching a raw URL.
// Modern HLS, trickplay, universal audio and original-file/download actions
// already require authorization; public artwork intentionally remains public.
internal static class MediaInventory
{
    internal static readonly Version ServerVersion = new(12, 4, 0, 0);

    internal static readonly Dictionary<(Type Controller, string Method), (string Template, string Verb)[]> Actions = new()
    {
        [(typeof(VideosController), nameof(VideosController.GetVideoStream))] =
            [("{itemId}/stream", "GET"), ("{itemId}/stream", "HEAD")],
        [(typeof(VideosController), nameof(VideosController.GetVideoStreamByContainer))] =
            [("{itemId}/stream.{container}", "GET"), ("{itemId}/stream.{container}", "HEAD")],
        [(typeof(AudioController), nameof(AudioController.GetAudioStream))] =
            [("{itemId}/stream", "GET"), ("{itemId}/stream", "HEAD")],
        [(typeof(AudioController), nameof(AudioController.GetAudioStreamByContainer))] =
            [("{itemId}/stream.{container}", "GET"), ("{itemId}/stream.{container}", "HEAD")],
        [(typeof(HlsSegmentController), nameof(HlsSegmentController.GetHlsAudioSegmentLegacy))] =
            [("Audio/{itemId}/hls/{segmentId}/stream.mp3", "GET"), ("Audio/{itemId}/hls/{segmentId}/stream.aac", "GET")],
        [(typeof(HlsSegmentController), nameof(HlsSegmentController.GetHlsVideoSegmentLegacy))] =
            [("Videos/{itemId}/hls/{playlistId}/{segmentId}.{segmentContainer}", "GET")],
        [(typeof(SubtitleController), nameof(SubtitleController.GetSubtitle))] =
            [("Videos/{routeItemId}/{routeMediaSourceId}/Subtitles/{routeIndex}/Stream.{routeFormat}", "GET")],
        [(typeof(SubtitleController), nameof(SubtitleController.GetSubtitleWithTicks))] =
            [("Videos/{routeItemId}/{routeMediaSourceId}/Subtitles/{routeIndex}/{routeStartPositionTicks}/Stream.{routeFormat}", "GET")],
        [(typeof(VideoAttachmentsController), nameof(VideoAttachmentsController.GetAttachment))] =
            [("{videoId}/{mediaSourceId}/Attachments/{index}", "GET")],

        // Live TV internal endpoints use tokenless FFmpeg URLs in this version.
        // Fail closed rather than invent a LAN/loopback authentication bypass.
        // This profile is for VOD; see the documented Live TV limitation.
        [(typeof(LiveTvController), nameof(LiveTvController.GetLiveRecordingFile))] =
            [("LiveRecordings/{recordingId}/stream", "GET")],
        [(typeof(LiveTvController), nameof(LiveTvController.GetLiveStreamFile))] =
            [("LiveStreamFiles/{streamId}/stream.{container}", "GET")]
    };
}
