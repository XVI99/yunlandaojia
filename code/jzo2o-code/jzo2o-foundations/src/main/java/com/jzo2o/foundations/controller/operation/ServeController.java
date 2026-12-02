// 声明当前类所在的包路径，属于运营端（operation）控制器包
package com.jzo2o.foundations.controller.operation;


// 分页查询结果的通用封装类（包含总条数、总页数、当前页数据列表）
import com.jzo2o.common.model.PageResult;
// 统一响应结果封装类（code/msg/data），提供 Result.ok()、Result.error() 等静态工厂方法
import com.jzo2o.common.model.Result;
// 区域分页查询请求 DTO（未被本类直接使用，属于冗余导入）
import com.jzo2o.foundations.model.domain.Serve;
import com.jzo2o.foundations.model.dto.request.RegionPageQueryReqDTO;
// 区域服务分页查询请求 DTO，用于接收前端传来的分页查询参数
import com.jzo2o.foundations.model.dto.request.ServePageQueryReqDTO;
// 区域响应 DTO（未被本类直接使用，属于冗余导入）
import com.jzo2o.foundations.model.dto.request.ServeUpsertReqDTO;
import com.jzo2o.foundations.model.dto.response.RegionResDTO;
// 区域服务响应 DTO，封装返回给前端的单条区域服务数据
import com.jzo2o.foundations.model.dto.response.ServeResDTO;
// 区域服务的业务逻辑接口，控制器通过它调用 Service 层完成具体业务
import com.jzo2o.foundations.service.IServeService;
// Swagger 注解：用于给整个控制器类打标签（分组说明）
import io.swagger.annotations.Api;
// Swagger 注解：用于给单个接口方法打说明（接口描述）
import io.swagger.annotations.ApiImplicitParam;
import io.swagger.annotations.ApiImplicitParams;
import io.swagger.annotations.ApiOperation;
// Spring 注解：按类型自动注入依赖（这里注入 Service Bean）
import org.springframework.beans.factory.annotation.Autowired;
// Spring MVC 注解：声明接口为 GET 请求方式
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.util.Date;
import java.util.List;
// Spring MVC 注解：为类下所有接口统一添加请求路径前缀
// Spring MVC 注解：标识该类为 REST 风格控制器，返回值自动序列化为 JSON


/**
 * 运营端 - 区域服务相关接口
 */
// ======================= @RestController 讲解 =======================
// 1. 本质：@RestController = @Controller + @ResponseBody 的组合注解
//
//    【@Controller 详解】
//    - @Controller 本身是 @Component 的派生注解：Spring 启动时的组件扫描（Component Scan）
//      会扫描到它，自动调用无参构造器创建该类的实例并注册到 IoC 容器中，成为受容器管理的 Bean
//    - IoC（控制反转）容器：对象的创建、装配、生命周期不再由程序员手动 new，而是交给
//      Spring 容器负责，需要用的时候通过依赖注入（如本类中的 @Autowired）获取
//    - 标识为控制器后，该类就能接收 HTTP 请求：DispatcherServlet（前端控制器，Spring MVC
//      的请求总入口）收到请求后，会根据 @RequestMapping 记录的映射关系找到对应类和方法处理
//
//    【@ResponseBody 详解】
//    - 传统 @Controller 的返回值会被"视图解析器（ViewResolver）"处理：例如方法返回
//      String "user/list"，视图解析器会把它当作视图名，拼接前缀后缀后跳转到
//      /WEB-INF/views/user/list.jsp 这类页面，属于"前后端不分离"的渲染方式
//    - 加上 @ResponseBody 后，返回值跳过视图解析器，由 HttpMessageConverter
//      （消息转换器）处理：对象默认经 Jackson 转成 JSON 字符串，直接写入 HTTP 响应体
//    - 前端（Vue/小程序等）拿到响应体中的 JSON 后自行渲染页面，属于"前后端分离"模式
//
//    因此 @RestController 适合纯接口（API）服务，@Controller 适合返回页面的传统 Web 应用
// 2. 请求分发：Spring MVC 的 DispatcherServlet 会扫描类上 @RequestMapping 及方法上
//    @GetMapping/@PostMapping 等注解，把匹配的 HTTP 请求路由到对应方法处理
// 3. 可选参数 value：@RestController("operationServeController") 指定了 Bean 名称，
//    本项目存在多个同名 ServeController（运营端/管理端），若不指定名称，
//    默认按类名生成 Bean 名称会互相冲突导致启动报错，因此显式命名加以区分
// 4. 对比 @Controller：若用 @Controller，返回 String 会被解析为视图名做页面跳转；
//    若想返回数据则需在每个方法上单独加 @ResponseBody，@RestController 省去了这一步
// =====================================================================
@RestController("operationServeController")
// 本控制器下所有接口的统一路径前缀：/operation/serve
@RequestMapping("/operation/serve")
// Swagger 文档中显示的接口分组标签："运营端 - 区域服务相关接口"
@Api(tags = "运营端 - 区域服务相关接口")
public class ServeController {

    // 自动注入区域服务业务接口的实现（IServeService 的实现类 ServeServiceImpl）
    @Autowired
    private IServeService serveService;

    // 接口完整路径：GET /operation/serve/page
    @GetMapping("/page")
    // Swagger 文档中该接口的说明文字
    @ApiOperation("区域服务分页查询")
    // 分页查询方法：参数不加注解时，Spring MVC 会按属性名自动绑定 GET 请求的查询参数到 DTO
    public PageResult<ServeResDTO> page(ServePageQueryReqDTO servePageQueryReqDTO) {
        // 将分页查询请求交给 Service 层处理，并把分页查询结果直接返回（JSON 格式）
        return serveService.findByPage(servePageQueryReqDTO);
    }


    @PostMapping("/batch")
    @ApiOperation("区域服务新增")
    public Result add(@RequestBody List<ServeUpsertReqDTO> dtoList) {
        serveService.add(dtoList);
        return Result.ok();
    }

    @PutMapping("/{id}")
    @ApiOperation("区域服务修改价格")
    @ApiImplicitParams({
            @ApiImplicitParam(name = "id", value = "区域服务id", required = true, dataTypeClass = Long.class),
            @ApiImplicitParam(name = "price", value = "区域服务修改之后的价格", required = true, dataTypeClass = BigDecimal.class)
    })
    public void update(@PathVariable("id") Long id, BigDecimal price) {
        serveService.updatePrice(id, price);
    }

    @DeleteMapping("/{id}")
    @ApiOperation("区域服务删除")
    @ApiImplicitParams({
            @ApiImplicitParam(name = "id", value = "区域服务id", required = true, dataTypeClass = Long.class)
    })
    public void delete(@PathVariable("id") Long id) {
        serveService.deleteById(id);
    }

    @PutMapping("/onSale/{id}")
    @ApiOperation("区域服务上架")
    @ApiImplicitParams({
            @ApiImplicitParam(name = "id", value = "区域服务id", required = true, dataTypeClass = Long.class)
    })
    public void onSale(@PathVariable("id") Long id) {
        serveService.onSale(id);
    }

    @PutMapping("/offSale/{id}")
    @ApiOperation("区域服务下架")
    @ApiImplicitParams({
            @ApiImplicitParam(name = "id", value = "区域服务id", required = true, dataTypeClass = Long.class)
    })
    public void offSale(@PathVariable("id") Long id) {
        serveService.offSale(id);
    }

    @PutMapping("/onHot/{id}")
    @ApiOperation("设置热门")
    @ApiImplicitParams({
            @ApiImplicitParam(name = "id", value = "区域服务id", required = true, dataTypeClass = Long.class)
    })
    public void onHot(@PathVariable("id") Long id) {
        serveService.setHot(id, true);
    }

    @PutMapping("/offHot/{id}")
    @ApiOperation("取消热门")
    @ApiImplicitParams({
            @ApiImplicitParam(name = "id", value = "区域服务id", required = true, dataTypeClass = Long.class)
    })
    public void offHot(@PathVariable("id") Long id) {
        serveService.setHot(id, false);
    }

}