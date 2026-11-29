"""Hand a file to the Android share sheet through the app's own FileProvider (no clipboard involved)."""


def share_file(path: str, mime: str = "text/csv", title: str = "Share") -> bool:
    """True when the system share sheet was opened. False off-Android or on any failure (callers show the saved path)."""
    try:
        from kivy.utils import platform
        if platform != "android":
            return False
        from jnius import autoclass, cast
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Intent = autoclass("android.content.Intent")
        File = autoclass("java.io.File")
        FileProvider = autoclass("androidx.core.content.FileProvider")
        activity = PythonActivity.mActivity
        uri = FileProvider.getUriForFile(activity, f"{activity.getPackageName()}.fileprovider", File(path))
        intent = Intent(Intent.ACTION_SEND)
        intent.setType(mime)
        intent.putExtra(Intent.EXTRA_STREAM, cast("android.os.Parcelable", uri))
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        activity.startActivity(Intent.createChooser(intent, title))
        return True
    except Exception as e:
        print(f"Notice: share sheet unavailable: {e}")
        return False
