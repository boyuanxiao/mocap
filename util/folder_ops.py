import os

# TODO: copy config.toml into each Trial folder and top, plus add cal file for intrinsics
def create_mocap_folder_structure(name):
    """
    Create a standardized folder structure for mocap data.

    Args:
        name: The name of the root folder for this mocap session

    Returns:
        base_path: The path to the created root folder
    """
    base_path = os.path.join("C:\\Users\\BoyuanXiao\\mocap", name)

    # Define the folder structure
    folders = [
        os.path.join(base_path, "Trial_1", "videos"),
        os.path.join(base_path, "calibration", "extrinsics", "ext_cam01_img"),
        os.path.join(base_path, "calibration", "extrinsics", "ext_cam02_img"),
        os.path.join(base_path, "calibration", "intrinsics", "int_cam01_img"),
        os.path.join(base_path, "calibration", "intrinsics", "int_cam02_img"),
    ]

    # Create all folders
    for folder in folders:
        os.makedirs(folder, exist_ok=True)
        print(f"Created: {folder}")

    print(f"\nFolder structure created successfully at: {base_path}")
    return base_path


def prefix_files_in_dir(directory, prefix):
    for filename in os.listdir(directory):
        old_path = os.path.join(directory, filename)
        if os.path.isfile(old_path):  # skip subdirectories
            new_filename = prefix + filename
            new_path = os.path.join(directory, new_filename)
            os.rename(old_path, new_path)
            print(f"Renamed: {filename} → {new_filename}")
