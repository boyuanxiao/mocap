import os
import shutil
import argparse

def create_mocap_folder_structure(name, num_cameras=2):
    """
    Create a standardized folder structure for mocap data.

    Args:
        name: The name of the root folder for this mocap session
        num_cameras: Number of cameras to create calibration folders for (default: 2)

    Returns:
        base_path: The path to the created root folder
    """
    base_path = os.path.join("C:\\Users\\BoyuanXiao\\mocap", name)

    # Define the folder structure
    folders = [os.path.join(base_path, "videos")]

    # Add calibration folders for each camera
    for i in range(1, num_cameras + 1):
        cam_num = f"{i:02d}"  # Format as 01, 02, 03, etc.
        folders.append(os.path.join(base_path, "calibration", "extrinsics", f"ext_cam{cam_num}_img"))
        folders.append(os.path.join(base_path, "calibration", "intrinsics", f"int_cam{cam_num}_img"))

    # Create all folders
    for folder in folders:
        os.makedirs(folder, exist_ok=True)
        print(f"Created: {folder}")

    # Copy the default Config.toml into the root folder
    default_config = r"C:\Users\BoyuanXiao\mocap\default_config\Config.toml"
    destination_config = os.path.join(base_path, "Config.toml")

    if os.path.exists(default_config):
        shutil.copy2(default_config, destination_config)
        print(f"Copied: {default_config} → {destination_config}")
    else:
        print(f"WARNING: Default config not found at {default_config}")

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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Create mocap folder structure")
    parser.add_argument("name", help="Name of the mocap session (e.g., 'pos5')")
    parser.add_argument("num_cameras", nargs="?", type=int, default=2,
                        help="Number of cameras (default: 2)")
    args = parser.parse_args()

    create_mocap_folder_structure(args.name, args.num_cameras)
