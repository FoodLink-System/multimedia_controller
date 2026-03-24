cmake_minimum_required(VERSION 3.0.2)
project(multimedia_controller)

find_package(catkin REQUIRED COMPONENTS
  rospy
  std_msgs
  foodlink_msgs
  deligo_msgs
)

catkin_package(
  CATKIN_DEPENDS rospy std_msgs foodlink_msgs deligo_msgs
)

catkin_install_python(PROGRAMS
  scripts/multimedia_controller_node.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

install(DIRECTORY launch/
  DESTINATION ${CATKIN_PACKAGE_SHARE_DESTINATION}/launch
  PATTERN ".git" EXCLUDE
)

install(DIRECTORY presets/
  DESTINATION ${CATKIN_PACKAGE_SHARE_DESTINATION}/presets
  PATTERN ".git" EXCLUDE
)

install(DIRECTORY config/
  DESTINATION ${CATKIN_PACKAGE_SHARE_DESTINATION}/config
  PATTERN ".git" EXCLUDE
)
