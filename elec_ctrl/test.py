def open_camera(
    camera_index: int,
    *,
    platform_name: Optional[str] = None,
    capture_factory=None,
):
    """Windows 使用 DirectShow，Linux/树莓派使用 V4L2。"""
    platform_name = os.name if platform_name is None else platform_name
    capture_factory = (
        cv2.VideoCapture
        if capture_factory is None
        else capture_factory
    )

    if platform_name == "nt":
        for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
            camera = capture_factory(camera_index, backend)
            if camera.isOpened():
                if backend == cv2.CAP_DSHOW:
                    camera.set(
                        cv2.CAP_PROP_FOURCC,
                        cv2.VideoWriter_fourcc(*"MJPG"),
                    )
                    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                    camera.set(cv2.CAP_PROP_FPS, 30)
                return camera
            camera.release()

        return capture_factory(camera_index)

    # Linux / Raspberry Pi
    camera = capture_factory(camera_index, cv2.CAP_V4L2)

    if camera.isOpened():
        camera.set(
            cv2.CAP_PROP_FOURCC,
            cv2.VideoWriter_fourcc(*"MJPG"),
        )
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        camera.set(cv2.CAP_PROP_FPS, 30)
        camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    return camera