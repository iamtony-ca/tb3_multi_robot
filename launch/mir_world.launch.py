#!/usr/bin/env python3
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Authors: Arshad Mehmood
# Modified for MiR250 Customization

import os
import yaml

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import (
    AppendEnvironmentVariable,
    IncludeLaunchDescription,
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node

from multi_robot_scripts.utils import load_sdf_with_namespace, create_namespaced_bridge_yaml

def generate_launch_description():
    # Paths
    tb3_multi_dir = get_package_share_directory('tb3_multi_robot')
    ros_gz_sim_dir = get_package_share_directory('ros_gz_sim')

    # Simulation config
    use_sim_time = LaunchConfiguration('use_sim_time', default='true')
    world_path = os.path.join(tb3_multi_dir, 'worlds', 'tb3_world.world')

    # Launch Gazebo server and client
    gzserver_cmd = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(ros_gz_sim_dir, 'launch', 'gz_sim.launch.py')),
        launch_arguments={'gz_args': f'-r -s -v2 {world_path}', 'on_exit_shutdown': 'true'}.items()
    )
    gzclient_cmd = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(ros_gz_sim_dir, 'launch', 'gz_sim.launch.py')),
        launch_arguments={'gz_args': '-g -v2', 'on_exit_shutdown': 'true'}.items()
    )

    # Main LaunchDescription
    ld = LaunchDescription()
    ld.add_action(gzserver_cmd)
    ld.add_action(gzclient_cmd)

    # Load robot config
    robot_config_path = os.path.join(tb3_multi_dir, 'config', 'robots.yaml')
    with open(robot_config_path, 'r') as f:
        config = yaml.safe_load(f)

    robots = [r for r in config['robots'] if r.get('enabled', True)]
    
    # Global default model (fallback)
    default_model = os.environ.get('TURTLEBOT3_MODEL', 'mir250')

    remappings = [("/tf", "tf"), ("/tf_static", "tf_static")]
    frame_prefix = LaunchConfiguration('frame_prefix', default='')

    # Loop through each robot in robots.yaml
    for robot in robots:
        namespace = robot['name']
        
        # Determine robot type: check yaml first, then env var
        r_type = robot.get('type', default_model)

        # ---------------------------------------------------------
        # Path Selection Logic for MiR250 vs TurtleBot3
        # ---------------------------------------------------------
        if r_type == 'mir250':
            model_dir = 'mir250'
            urdf_file_name = 'mir250.urdf'
            bridge_yaml_name = 'mir250_bridge.yaml'
        else:
            # Legacy TurtleBot3 pathing
            model_dir = f'turtlebot3_{r_type}'
            urdf_file_name = f'turtlebot3_{r_type}.urdf'
            bridge_yaml_name = f'{r_type}_bridge.yaml'
        # ---------------------------------------------------------

        # 1. Load URDF
        urdf_path = os.path.join(tb3_multi_dir, 'urdf', urdf_file_name)
        if not os.path.exists(urdf_path):
            print(f"[ERROR] URDF not found: {urdf_path}")
            continue
            
        with open(urdf_path, 'r') as infp:
            robot_desc = infp.read()

        # 2. Load SDF
        sdf_path = os.path.join(tb3_multi_dir, 'models', model_dir, 'model.sdf')
        if not os.path.exists(sdf_path):
            print(f"[ERROR] SDF not found: {sdf_path}")
            continue

        patched_sdf = load_sdf_with_namespace(sdf_path, namespace)

        # 3. Nodes
        robot_state_publisher = Node(
            package='robot_state_publisher',
            executable='robot_state_publisher',
            name='robot_state_publisher',
            namespace=namespace,
            remappings=remappings,
            output='screen',
            parameters=[{
                'use_sim_time': use_sim_time,
                'robot_description': robot_desc,
                'frame_prefix': PythonExpression(["'", frame_prefix, "/'"])
            }])

        spawner_node = Node(
            package='ros_gz_sim',
            executable='create',
            namespace=namespace,
            arguments=[
                '-name', f'{namespace}_{r_type}',
                '-string', patched_sdf,
                '-x', str(robot['x_pose']),
                '-y', str(robot['y_pose']),
                '-z', str(robot.get('z_pose', 0.1)),
            ],
            output='screen',
        )

        # 4. Bridge
        bridge_template = os.path.join(tb3_multi_dir, 'params', bridge_yaml_name)
        if not os.path.exists(bridge_template):
            print(f"[WARNING] Bridge yaml not found: {bridge_template}. Skipping bridge for {namespace}")
        else:
            namespaced_bridge = create_namespaced_bridge_yaml(bridge_template, namespace)

            bridge_node = Node(
                package='ros_gz_bridge',
                executable='parameter_bridge',
                arguments=['--ros-args', '-p', f'config_file:={namespaced_bridge}'],
                output='screen',
            )
            ld.add_action(bridge_node)

        # Add image bridge if model has camera (MiR250 in this setup does not rely on camera bridge yet)
        # If needed, add condition: if r_type == 'waffle' or ...
        
        ld.add_action(robot_state_publisher)
        ld.add_action(spawner_node)

    # Global clock bridge
    clock_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='clock_bridge',
        output='screen',
        arguments=['/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock'],
    )
    ld.add_action(clock_bridge)

    # Add GZ model path to env
    ld.add_action(AppendEnvironmentVariable(
        'GZ_SIM_RESOURCE_PATH',
        os.path.join(tb3_multi_dir, 'models'))
    )

    return ld