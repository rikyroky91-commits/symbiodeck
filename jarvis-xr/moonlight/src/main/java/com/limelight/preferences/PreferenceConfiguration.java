package com.limelight.preferences;

/**
 * Le impostazioni dello streaming che il decoder di Moonlight legge. In Moonlight vengono dalle preferenze
 * dell'utente; in Jarvis XR le sceglie l'app (risoluzione e refresh del pannello, codec, bitrate).
 */
public class PreferenceConfiguration {
    public enum FormatOption { AUTO, FORCE_AV1, FORCE_HEVC, FORCE_H264 }

    public static final int FRAME_PACING_MIN_LATENCY = 0;
    public static final int FRAME_PACING_BALANCED = 1;
    public static final int FRAME_PACING_CAP_FPS = 2;
    public static final int FRAME_PACING_MAX_SMOOTHNESS = 3;

    public int width = 2560;
    public int height = 1440;
    public int fps = 90;
    public int bitrate = 80000;   // kbps
    public FormatOption videoFormat = FormatOption.AUTO;
    public int framePacing = FRAME_PACING_BALANCED;
    public boolean fullRange = false;
    public boolean enableVrMode = false;        // la stereo 3D di Moonlight XR non serve: schermo piatto nel pannello
    public boolean enablePerfOverlay = false;
    public boolean enableGlRenderPath = false;   // decodifica direttamente sulla Surface del pannello (compositore)
}
