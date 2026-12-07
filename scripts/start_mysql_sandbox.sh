#!/bin/bash
# Sandbox-only helper: (re)start the local mysqld if it is not running.
mysqladmin ping --silent 2>/dev/null && { echo "mysqld already running"; exit 0; }
mkdir -p /var/run/mysqld && chown mysql:mysql /var/run/mysqld
(setsid nohup mysqld --user=mysql >/tmp/mysqld.log 2>&1 &)
for i in $(seq 1 120); do mysqladmin ping --silent 2>/dev/null && { echo "mysqld started"; exit 0; }; sleep 1; done
echo "mysqld failed to start"; exit 1
