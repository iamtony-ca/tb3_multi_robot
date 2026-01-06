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
# Modified for Multi-Model Support (MiR250 + TB3)

import os
import yaml

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    LogInfo
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from multi_robot_scripts.utils import generate_rviz_config

def generate_launch_description():
    # ───── Set up paths and environment ────────────────────────────────────────
    tb3_multi_dir = get_package_share_directory('tb3_multi_robot')
    robot_config_path = os.path.join(tb3_multi_dir, 'config', 'robots.yaml')
    rviz_template_path = os.path.join(tb3_multi_dir, 'rviz', 'tb3_navigation2.rviz')
    default_map_path = os.path.join(tb3_multi_dir, 'map', 'map.yaml')

    # Default fallback model if type is not specified
    default_tb3_model = os.environ.get('TURTLEBOT3_MODEL', 'burger')

    # ───── Launch arguments ────────────────────────────────────────────────────
    declare_map_arg = DeclareLaunchArgument(
        'map',
        default_value=default_map_path,
        description='Full path to the map file to load.'
    )

    declare_sim_time_arg = DeclareLaunchArgument(
        'use_sim_time',
        default_value='true',
        description='Use simulation (Gazebo) clock if true.'
    )

    # Create main launch description
    ld = LaunchDescription()
    ld.add_action(declare_map_arg)
    ld.add_action(declare_sim_time_arg)

    # Load robot configurations
    with open(robot_config_path, 'r') as f:
        robots = [r for r in yaml.safe_load(f)['robots'] if r.get('enabled', True)]

    use_sim_time = LaunchConfiguration('use_sim_time')
    map_path = LaunchConfiguration('map')

    # Per-robot bringup
    for robot in robots:
        robot_name = robot['name']
        namespace = f'/{robot_name}'
        
        # [수정됨] 로봇 타입에 따라 적절한 파라미터 파일 선택
        # robots.yaml에 type이 없으면 환경변수 또는 burger를 기본값으로 사용
        r_type = robot.get('type', default_tb3_model)
        
        # MiR250인 경우와 기존 TB3인 경우 파일명 매핑
        if r_type == 'mir250':
            param_file_name = 'mir250_nav2_params.yaml'
        else:
            param_file_name = f'{r_type}_nav2_params.yaml'
            
        param_file_path = os.path.join(tb3_multi_dir, 'params', param_file_name)

        # RViz 설정 생성
        rviz_config = generate_rviz_config(robot_name, rviz_template_path)

        ld.add_action(LogInfo(msg=[
            f'[Launch] Spawning {robot_name} (Type: {r_type}) with params: ', param_file_path
        ]))

        # Nav2 Bringup 실행 (개별 파라미터 파일 적용)
        nav2_launch = IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(
                    get_package_share_directory('nav2_bringup'),
                    'launch',
                    'bringup_launch.py'
                )
            ),
            launch_arguments={
                'map': map_path,
                'use_sim_time': use_sim_time,
                'params_file': param_file_path, # 로봇별 전용 파라미터 전달
                'use_namespace': 'true',
                'namespace': robot_name,
                'autostart': 'true',
                'use_composition': 'True' # 리소스 절약을 위해 Composition 사용 권장
            }.items()
        )

        rviz_node = Node(
            package='rviz2',
            executable='rviz2',
            name='rviz2',
            namespace=namespace,
            arguments=['-d', rviz_config],
            parameters=[{'use_sim_time': use_sim_time, 'log_level': 'warn'}],
            remappings=[
                ('/tf', 'tf'),
                ('/tf_static', 'tf_static')
            ],
            output='screen'
        )

        ld.add_action(nav2_launch)
        ld.add_action(rviz_node)

    return ld