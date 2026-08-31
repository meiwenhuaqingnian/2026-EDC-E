import glob
import serial
from collections import deque

import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32MultiArray


# ROS输入:
# [x1,y1,th,x2,y2,
#  x1,y1,th,x2,y2,...]
#
# 串口输出:
# [x1,y1,th,x2,y2,a]
#
# a表示本次输入的数据条数
            # ros2 topic pub --once /serial_send std_msgs/msg/Float32MultiArray \
            # "{data:[1.0,2.0,0.1,3.0,4.0,
            #        5.0,6.0,0.2,7.0,8.0,
            #        9.0,10.0,0.3,11.0,12.0,
            #        13.0,14.0,0.4,15.0,16.0]}"

class OnDemandSerialSender(Node):

    def __init__(self):

        super().__init__(
            'on_demand_serial_sender'
        )


        # 发布单片机反馈

        self.publisher = self.create_publisher(
            Float32MultiArray,
            '/serial_answer',
            20
        )


        # 接收ROS数据

        self.subscription = self.create_subscription(
            Float32MultiArray,
            '/serial_send',
            self.serial_send_callback,
            10
        )


        # 串口

        self.serial_port = None

        self.connect_serial()



        # 数据队列

        self.send_queue = deque(
            maxlen=4
        )


        # 当前发送数据

        self.current_cmd = None


        # 本次输入数据条数

        self.data_count = 0



        # 等待ACK

        self.waiting_ack = False



        # 定时读取串口

        self.timer = self.create_timer(
            0.01,
            self.read_serial
        )



    # ==================================
    # 查找串口
    # ==================================

    def find_available_ports(self):

        return (
            glob.glob('/dev/ttyUSB*')
            +
            glob.glob('/dev/ttyACM*')
        )



    # ==================================
    # 打开串口
    # ==================================

    def connect_serial(self):

        ports = self.find_available_ports()


        if len(ports)==0:

            self.get_logger().error(
                "没有找到串口"
            )

            return


        try:

            self.serial_port = serial.Serial(
                ports[0],
                230400,
                timeout=0.01
            )


            self.get_logger().info(
                f"串口连接成功:{ports[0]}"
            )


        except Exception as e:

            self.get_logger().error(
                f"串口打开失败:{e}"
            )



    # ==================================
    # ROS数据接收
    # ==================================

    def serial_send_callback(self,msg):


        data = list(msg.data)



        # 必须是5的倍数

        if len(data)%5 !=0:


            self.get_logger().error(
                f"数据长度错误:{len(data)}"
            )

            return



        # 计算输入多少条

        count = len(data)//5


        self.data_count = count



        if count > 4:

            self.get_logger().warning(
                "超过4条，只接收前4条"
            )

            count = 4



        # 清空旧队列

        self.send_queue.clear()



        # 分割数据

        for i in range(count):


            cmd = data[
                i*5:
                i*5+5
            ]


            self.send_queue.append(cmd)



        queue_str = "\n".join(
            [
                str(
                    [round(x,3) for x in cmd]
                )
                for cmd in self.send_queue
            ]
        )


        self.get_logger().info(
            f"输入数量:{self.data_count}\n"
            f"加入队列:\n{queue_str}"
        )



        self.try_send_next()



    # ==================================
    # 发送下一条
    # ==================================

    def try_send_next(self):


        if self.waiting_ack:

            return



        if len(self.send_queue)==0:

            return



        self.current_cmd = (
            self.send_queue.popleft()
        )



        self.send_command(
            self.current_cmd
        )


        self.waiting_ack=True



    # ==================================
    # 串口发送
    # ==================================

    def send_command(self,cmd):


        if self.serial_port is None:

            return



        # 原5个数据

        data = ','.join(
            [
                f"{x:.3f}"
                for x in cmd
            ]
        )


        # 增加第6个数据:
        # 本次输入数量

        packet = (
            data
            +
            f",{self.data_count}\n"
        )



        try:

            self.serial_port.write(
                packet.encode()
            )


            self.get_logger().info(
                f"发送:{packet.strip()}"
            )


        except Exception as e:


            self.get_logger().error(
                f"发送失败:{e}"
            )



    # ==================================
    # 读取单片机反馈
    # ==================================

    def read_serial(self):


        if self.serial_port is None:

            return



        try:
  

            if self.serial_port.in_waiting:


                data = (
                    self.serial_port
                    .readline()
                    .decode()
                    .strip()
                )


                self.get_logger().info(
                    f"收到单片机:{data}"
                )



                if data=="OK":


                    self.waiting_ack=False


                    self.publish_answer(
                        True
                    )


                    self.try_send_next()



                elif data=="ERROR":


                    self.waiting_ack=False


                    self.publish_answer(
                        False
                    )



        except Exception as e:


            self.get_logger().error(
                str(e)
            )



    # ==================================
    # 发布反馈
    # ==================================

    def publish_answer(self,success):


        msg = Float32MultiArray()


        if success:

            msg.data=[0.0]

        else:

            msg.data=[1.0]


        self.publisher.publish(msg)




def main(args=None):


    rclpy.init(args=args)


    node = OnDemandSerialSender()


    rclpy.spin(node)


    node.destroy_node()


    rclpy.shutdown()



if __name__=="__main__":

    main()